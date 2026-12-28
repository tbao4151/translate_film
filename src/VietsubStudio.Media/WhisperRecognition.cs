using System.Globalization;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text.Json;
using VietsubStudio.Core;

namespace VietsubStudio.Media;

internal static class WhisperRecognition
{
    internal const long ChunkMs = 300000;
    private const long OverlapMs = 3000;
    private const string Version = "zh-whisper-1";

    private static string Identity(string path)
    {
        var file = new FileInfo(path);
        if (!file.Exists) throw new FileNotFoundException($"Không tìm thấy {file.Name}.");
        return $"{file.FullName}|{file.Length}|{file.LastWriteTimeUtc.Ticks}";
    }

    private static string Fingerprint(params string[] values) =>
        Convert.ToHexString(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(values)));

    internal static async Task<Cue[]> RunAsync(string video, long durationMs, RecognitionOptions options,
        string cacheDir, IProgress<JobProgress>? progress, CancellationToken ct)
    {
        if (string.IsNullOrWhiteSpace(options.WhisperModel))
            throw new ArgumentException("Chọn model Whisper đa ngôn ngữ (.bin).");
        string model = NativeTool.LocalPath(options.WhisperModel);
        if (!model.EndsWith(".bin", StringComparison.OrdinalIgnoreCase) ||
            Path.GetFileName(model).Contains(".en", StringComparison.OrdinalIgnoreCase))
            throw new ArgumentException("Chọn model Whisper đa ngôn ngữ (.bin).");
        string? cli = null;
        if (!string.IsNullOrWhiteSpace(options.WhisperExe))
        {
            cli = NativeTool.LocalPath(options.WhisperExe);
            if (!Path.GetFileName(cli).Equals(OperatingSystem.IsWindows() ? "whisper-cli.exe" : "whisper-cli",
                StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("Chỉ chọn chương trình whisper-cli chính thức.");
        }

        string vadPath = Path.Combine(Path.GetDirectoryName(model)!, "ggml-silero-v6.2.0.bin");
        string? vad = File.Exists(vadPath) ? vadPath : null;
        string key = Fingerprint(Version, Identity(video), Identity(model), Identity(NativeTool.Resolve("ffmpeg")),
            cli == null ? "filter" : Identity(cli), vad == null ? "" : Identity(vad), options.AudioIndex.ToString(CultureInfo.InvariantCulture));
        string folder = Path.Combine(cacheDir, "whisper", key);
        Directory.CreateDirectory(folder);
        int count = checked((int)((durationMs - 1) / ChunkMs + 1));
        var result = new List<Cue>();
        for (int i = 0; i < count; i++)
        {
            ct.ThrowIfCancellationRequested();
            long from = i * ChunkMs;
            long to = Math.Min(durationMs, from + ChunkMs);
            long offset = Math.Max(0, from - OverlapMs);
            long length = Math.Min(durationMs, to + OverlapMs) - offset;
            string cacheFile = Path.Combine(folder, $"{i:D6}.json");
            string signature = Fingerprint(key, $"{i}:{offset}:{length}");
            var local = await TryReadAsync(cacheFile, signature, ct).ConfigureAwait(false);
            string detail = local is not null ? "Dùng lại checkpoint" : vad == null ? "CPU · chưa có VAD Silero" : "CPU · VAD Silero";
            progress?.Report(new JobProgress("Whisper.cpp", i, count, detail));
            if (local is null)
            {
                local = await TranscribeAsync(video, options.AudioIndex, offset, length, cli, model, vad, ct).ConfigureAwait(false);
                await SaveAsync(cacheFile, signature, local, ct).ConfigureAwait(false);
            }
            AppendChunk(result, local, offset, from, to, durationMs);
            progress?.Report(new JobProgress("Whisper.cpp", i + 1, count, $"{result.Count} câu"));
        }
        return [.. result];
    }

    private static async Task<Cue[]> TranscribeAsync(string video, int audioIndex, long offset, long length,
        string? cli, string model, string? vad, CancellationToken ct)
    {
        using var scratch = new ScratchDirectory();
        var disk = new DriveInfo(Path.GetPathRoot(scratch.Path)!);
        if (disk.AvailableFreeSpace < length * 32 + 16 * 1024 * 1024)
            throw new IOException("Không đủ dung lượng để trích âm thanh.");
        static string Seconds(long ms) => (ms / 1000m).ToString(CultureInfo.InvariantCulture);
        await NativeTool.FfmpegAsync(["-ss", Seconds(offset), .. NativeTool.LocalInput, "-i", video,
            "-map", $"0:{audioIndex}", "-t", Seconds(length), "-af", "aresample=async=1:first_pts=0,dynaudnorm=f=250:g=9:m=8:p=0.9",
            "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", "-bitexact", "voice.wav"], ct, scratch.Path).ConfigureAwait(false);

        if (!await HasSignalAsync(Path.Combine(scratch.Path, "voice.wav"), ct).ConfigureAwait(false)) return [];
        if (cli == null)
        {
            string filter = $"whisper=model={FilterPath(model)}:language=zh:queue=15:use_gpu=false:destination=zh.srt:format=srt";
            if (vad != null) filter += ":vad_model=" + FilterPath(vad);
            await NativeTool.FfmpegAsync(["-i", "voice.wav", "-af", filter, "-f", "null", "-"], ct, scratch.Path)
                .ConfigureAwait(false);
        }
        else
        {
            string[] detection = vad == null ? [] : ["--vad", "--vad-model", vad];
            await NativeTool.RunAsync(cli, ["-m", model, "-l", "zh", "-f", "voice.wav", "-osrt", "-of", "zh", "-ng", .. detection],
                ct, scratch.Path).ConfigureAwait(false);
        }
        return await SubtitleFile.ReadAsync(Path.Combine(scratch.Path, "zh.srt"), $"whisper:{audioIndex}", ct).ConfigureAwait(false);
    }

    private static string FilterPath(string path)
    {
        // FFmpeg parses the graph and then the option value. Keep the path literal at both levels.
        if (path.Contains('\'') || path.Any(char.IsControl))
            throw new ArgumentException("Đường dẫn model không được chứa dấu nháy đơn hoặc ký tự điều khiển.");
        return "'" + path.Replace('\\', '/').Replace(":", @"\:") + "'";
    }

    private static async Task<bool> HasSignalAsync(string wav, CancellationToken ct)
    {
        // FFmpeg -bitexact mono PCM16 writes a 44-byte RIFF header for these small chunks.
        await using var input = File.OpenRead(wav);
        if (input.Length < 44) throw new InvalidDataException("Không đọc được âm thanh.");
        input.Position = 44;
        byte[] buffer = new byte[65536];
        int read;
        while ((read = await input.ReadAsync(buffer, ct).ConfigureAwait(false)) != 0)
            if (MemoryMarshal.Cast<byte, short>(buffer.AsSpan(0, read)).ContainsAnyExceptInRange((short)-1, (short)1)) return true;
        return false;
    }

    internal static void AppendChunk(List<Cue> result, Cue[] local, long offset, long from, long to, long duration)
    {
        foreach (var cue in local)
        {
            long start = offset + cue.StartMs;
            long end = Math.Min(duration, offset + cue.EndMs);
            // An utterance may straddle the boundary in both chunks with its estimated centre
            // on opposite sides. Retain both candidates until their actual text can be compared.
            if (start >= to || end <= from || start >= end) continue;
            string issue = !SubtitleFile.Han().IsMatch(cue.Chinese) || end - start > 10000
                ? "ASR - Rà soát lời nhận diện" : "";
            if (result.Count > 0 && result[^1].EndMs > start)
            {
                var previous = result[^1];
                if (previous.Chinese == cue.Chinese)
                {
                    result[^1] = previous with { EndMs = Math.Max(previous.EndMs, end) };
                    continue;
                }
                if (previous.StartMs + 1 >= end)
                    throw new InvalidDataException("Whisper trả mốc chồng lấn không thể căn chỉnh.");
                long split = Math.Clamp((Math.Min(previous.EndMs, end) + start) / 2, previous.StartMs + 1, end - 1);
                issue = "ASR - Rà soát ranh giới nhận diện";
                result[^1] = previous with { EndMs = split, Issue = issue };
                start = split;
                end = Math.Max(previous.EndMs, end);
            }
            result.Add(cue with { Id = $"c{result.Count + 1:D6}", StartMs = start, EndMs = end, Issue = issue });
        }
    }

    private sealed record Checkpoint(string Signature, Cue[] Cues);

    private static string Signature(string identity, Cue[] cues) =>
        Fingerprint(identity, JsonSerializer.Serialize(cues));

    private static async Task<Cue[]?> TryReadAsync(string file, string identity, CancellationToken ct)
    {
        if (!File.Exists(file) || new FileInfo(file).Length > 8 * 1024 * 1024) return null;
        try
        {
            await using var input = File.OpenRead(file);
            var record = await JsonSerializer.DeserializeAsync<Checkpoint>(input, cancellationToken: ct).ConfigureAwait(false);
            return record?.Cues is not null && record.Signature == Signature(identity, record.Cues) ? record.Cues : null;
        }
        catch (JsonException) { return null; }
    }

    private static async Task SaveAsync(string file, string identity, Cue[] cues, CancellationToken ct)
    {
        string partial = $"{file}.{Guid.NewGuid():N}.part";
        try
        {
            await using (var output = new FileStream(partial, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                await JsonSerializer.SerializeAsync(output, new Checkpoint(Signature(identity, cues), cues),
                    cancellationToken: ct).ConfigureAwait(false);
                output.Flush(flushToDisk: true);
            }
            ct.ThrowIfCancellationRequested();
            File.Move(partial, file, overwrite: true);
        }
        finally { File.Delete(partial); }
    }
}
