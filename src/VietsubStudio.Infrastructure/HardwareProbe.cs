using System.Runtime.InteropServices;
using VietsubStudio.Media;

namespace VietsubStudio.Infrastructure;

public static class HardwareProbe
{
    // MEMORYSTATUSEX has seven 64-bit counters after the two 32-bit fields.
    [StructLayout(LayoutKind.Explicit, Size = 64)]
    private struct MemoryStatus
    {
        [FieldOffset(0)] public uint Length;
        [FieldOffset(8)] public ulong TotalPhysical;
        [FieldOffset(16)] public ulong AvailablePhysical;
    }

    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("kernel32.dll", ExactSpelling = true)]
    private static extern int GlobalMemoryStatusEx(ref MemoryStatus status);

    public static Task<string> InspectAsync(CancellationToken ct) => Task.Run(async () =>
    {
        const double gib = 1024d * 1024 * 1024;
        var memory = new MemoryStatus { Length = (uint)Marshal.SizeOf<MemoryStatus>() };
        string ram = GlobalMemoryStatusEx(ref memory) == 0 ? "chưa rõ" :
            $"{memory.AvailablePhysical / gib:F1}/{memory.TotalPhysical / gib:F1} GiB";
        string disk = "chưa rõ";
        try
        {
            var temp = new DriveInfo(Path.GetPathRoot(NativeTool.LocalPath(Path.GetTempPath()))!);
            if (temp.DriveType == DriveType.Fixed) disk = $"{temp.AvailableFreeSpace / gib:F1} GiB";
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or ArgumentException) { }

        string smi = Path.Combine(Environment.SystemDirectory, "nvidia-smi.exe");
        string gpu = File.Exists(smi) ? await ProbeAsync(smi,
            ["--query-gpu=name,driver_version,memory.total,memory.free", "--format=csv,noheader,nounits"], ct) : "";
        var filters = await ProbeAsync("ffmpeg", ["-nostdin", "-hide_banner", "-filters"], ct);
        var encoders = await ProbeAsync("ffmpeg", ["-nostdin", "-hide_banner", "-encoders"], ct);
        ct.ThrowIfCancellationRequested();
        return $"RAM khả dụng {ram} · Ổ tạm còn {disk}\n{GpuSummary(gpu)}\n" +
            $"FFmpeg · {Features(filters, "whisper", "dynaudnorm", "ass")} · {Features(encoders, "h264_nvenc", "libx264")}\n" +
            "Nhận diện bằng CPU. NVENC cần GPU tương thích. Xuất MP4 có thể dùng libx264 dự phòng.";
    }, ct);

    private static async Task<string> ProbeAsync(string exe, string[] args, CancellationToken ct)
    {
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(ct);
        timeout.CancelAfter(TimeSpan.FromSeconds(5));
        try
        {
            return await NativeTool.RunAsync(exe, args, timeout.Token, Environment.SystemDirectory)
                .ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (!ct.IsCancellationRequested) { return ""; }
        catch (Exception ex) when (ex is IOException or InvalidOperationException or UnauthorizedAccessException
            or ArgumentException or System.ComponentModel.Win32Exception) { return ""; }
    }

    private static string Features(string output, params string[] names)
    {
        if (string.IsNullOrWhiteSpace(output)) return $"{string.Join("/", names)} chưa rõ";
        var listed = output.Split('\n').Select(line => line.Split(' ', StringSplitOptions.RemoveEmptyEntries))
            .Where(fields => fields.Length >= 2).Select(fields => fields[1]).ToHashSet(StringComparer.Ordinal);
        return string.Join(", ", names.Select(name => listed.Contains(name) ? name : $"thiếu {name}"));
    }

    private static string GpuSummary(string output)
    {
        var cards = new List<string>();
        foreach (string row in output.Split('\n', StringSplitOptions.RemoveEmptyEntries))
        {
            var fields = row.Split(',', StringSplitOptions.TrimEntries);
            if (fields.Length != 4 || fields[0].Length is 0 or > 100 ||
                fields[0].Any(c => !char.IsAsciiLetterOrDigit(c) && !" .-_()".Contains(c)) ||
                !Version.TryParse(fields[1], out _) || !int.TryParse(fields[2], out int total) ||
                !int.TryParse(fields[3], out int free) || total <= 0 || free < 0 || free > total) continue;
            string name = fields[0].StartsWith("NVIDIA ", StringComparison.Ordinal) ? fields[0] : $"NVIDIA {fields[0]}";
            cards.Add($"{name} · driver {fields[1]} · VRAM còn {free}/{total} MiB");
            if (cards.Count == 4) break;
        }
        return cards.Count == 0 ? "Chưa đọc được thông tin GPU NVIDIA." : string.Join('\n', cards);
    }
}
