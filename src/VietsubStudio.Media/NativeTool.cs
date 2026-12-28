using System.ComponentModel;
using System.Diagnostics;
using System.Text;

namespace VietsubStudio.Media;

internal static class NativeTool
{
    // Do not let a playlist disguised as a video cause network requests or open other files.
    internal static readonly string[] LocalInput =
        ["-protocol_whitelist", "file", "-format_whitelist", "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpegts"];

    internal static string LocalPath(string path)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(path);
        string full = Path.GetFullPath(path);
        if (full.StartsWith(@"\\", StringComparison.Ordinal) || full.AsSpan(Path.GetPathRoot(full)!.Length).Contains(':'))
            throw new ArgumentException("Chỉ hỗ trợ tệp trên ổ đĩa cục bộ.");
        return full;
    }

    internal static string Resolve(string command)
    {
        if (Path.IsPathFullyQualified(command) && File.Exists(LocalPath(command)))
            return command;

        string name = OperatingSystem.IsWindows() ? command + ".exe" : command;
        foreach (string dir in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(Path.PathSeparator))
        {
            if (!Path.IsPathFullyQualified(dir) || dir.StartsWith(@"\\", StringComparison.Ordinal)) continue;
            string candidate = Path.Combine(dir, name);
            if (File.Exists(candidate)) return candidate;
        }
        throw new FileNotFoundException($"Không tìm thấy {Path.GetFileName(command)}. Kiểm tra đường dẫn và PATH.");
    }

    internal static Task<string> FfmpegAsync(string[] args, CancellationToken ct, string? workingDir = null) =>
        RunAsync("ffmpeg", ["-v", "error", "-nostdin", "-n", .. args], ct, workingDir);

    internal static async Task<string> RunAsync(string command, string[] args, CancellationToken ct, string? workingDir = null)
    {
        ct.ThrowIfCancellationRequested();
        var start = new ProcessStartInfo(Resolve(command))
        {
            WorkingDirectory = workingDir ?? Path.GetTempPath(),
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Encoding.UTF8,
            StandardErrorEncoding = Encoding.UTF8
        };
        start.Environment.Remove("FFREPORT");
        foreach (string item in args) start.ArgumentList.Add(item);
        using var process = new Process { StartInfo = start };
        string tool = Path.GetFileName(command);
        try { process.Start(); }
        catch (Win32Exception) { throw new InvalidOperationException($"Không thể chạy {tool}. Kiểm tra cài đặt và quyền thực thi."); }

        using var cancel = ct.Register(() =>
        {
            try { process.Kill(entireProcessTree: true); }
            catch (InvalidOperationException) { }
            catch (Win32Exception) { }
        });
        var stdout = ReadAsync(process.StandardOutput, 2 * 1024 * 1024);
        var stderr = ReadAsync(process.StandardError, 8192);
        await process.WaitForExitAsync(CancellationToken.None).ConfigureAwait(false);
        string output = await stdout.ConfigureAwait(false);
        string diagnostics = await stderr.ConfigureAwait(false);
        ct.ThrowIfCancellationRequested();
        if (process.ExitCode != 0)
        {
            // Avoid reflecting film paths, metadata, or transcribed speech from stderr.
            if (diagnostics.Contains("No space left", StringComparison.OrdinalIgnoreCase))
                throw new IOException("Không đủ dung lượng đĩa.");
            if (diagnostics.Contains("No such filter", StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("FFmpeg thiếu bộ lọc cần thiết. Kiểm tra whisper, ass và dynaudnorm.");
            throw new NativeToolException($"{tool} dừng (mã {process.ExitCode}). Kiểm tra nguồn, codec và bản cài đặt.");
        }
        return output;
    }

    private static async Task<string> ReadAsync(StreamReader reader, int limit)
    {
        // Drain both pipes, even after hitting the diagnostic limit.
        var result = new StringBuilder();
        var buffer = new char[4096];
        while (await reader.ReadAsync(buffer).ConfigureAwait(false) is int count && count > 0)
            result.Append(buffer, 0, Math.Min(count, limit - result.Length));
        return result.ToString();
    }
}

internal sealed class NativeToolException(string message) : InvalidOperationException(message);

internal sealed class ScratchDirectory : IDisposable
{
    private readonly DirectoryInfo directory = Directory.CreateTempSubdirectory("Vietsub-");
    internal string Path => directory.FullName;
    public void Dispose()
    {
        // Delete only regular files created in this job's own, non-recursive scratch area.
        try
        {
            foreach (var file in directory.EnumerateFiles()) file.Delete();
            directory.Delete();
        }
        catch (IOException) { }
        catch (UnauthorizedAccessException) { }
    }
}
