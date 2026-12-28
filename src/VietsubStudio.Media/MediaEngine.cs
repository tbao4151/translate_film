using System.Globalization;
using System.Text.Json;
using VietsubStudio.Core;

namespace VietsubStudio.Media;

public sealed class MediaEngine
{
    public async Task<byte[]> FrameAsync(string video, long timeMs, CancellationToken ct)
    {
        ArgumentOutOfRangeException.ThrowIfNegative(timeMs);
        using var scratch = new ScratchDirectory();
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(ct);
        deadline.CancelAfter(TimeSpan.FromSeconds(12));
        string seconds = (timeMs / 1000m).ToString(CultureInfo.InvariantCulture);
        await NativeTool.FfmpegAsync(["-ss", seconds, .. NativeTool.LocalInput, "-i", NativeTool.LocalPath(video),
            "-map", "0:V:0", "-frames:v", "1", "-vf", "scale=960:540:force_original_aspect_ratio=decrease",
            "-an", "-sn", "frame.png"], deadline.Token, scratch.Path).ConfigureAwait(false);
        return await File.ReadAllBytesAsync(Path.Combine(scratch.Path, "frame.png"), deadline.Token).ConfigureAwait(false);
    }

    public async Task<VideoInfo> ProbeAsync(string video, CancellationToken ct)
    {
        video = NativeTool.LocalPath(video);
        if (!File.Exists(video)) throw new FileNotFoundException("Không tìm thấy video.");
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(ct);
        timeout.CancelAfter(TimeSpan.FromSeconds(45));
        string json;
        try
        {
            json = await NativeTool.RunAsync("ffprobe",
                ["-v", "error", .. NativeTool.LocalInput, "-show_entries",
                 "format=duration:stream=codec_type,codec_name,width,height,index:stream_disposition=attached_pic:stream_tags=language,title:stream_side_data=rotation",
                 "-of", "json", "-i", video], timeout.Token).ConfigureAwait(false);
        }
        catch (OperationCanceledException) when (!ct.IsCancellationRequested)
        {
            throw new TimeoutException("FFprobe quá thời gian đọc video.");
        }
        using var document = JsonDocument.Parse(json);
        var root = document.RootElement;
        if (!root.TryGetProperty("format", out var format) ||
            !decimal.TryParse(Get(format, "duration"), NumberStyles.Float, CultureInfo.InvariantCulture, out var seconds) ||
            seconds <= 0 || seconds > long.MaxValue / 1000)
            throw new InvalidDataException("Không xác định được thời lượng video.");

        int width = 0, height = 0;
        string codec = "";
        List<Track> audio = [], subtitles = [];
        foreach (var stream in root.GetProperty("streams").EnumerateArray())
        {
            string type = Get(stream, "codec_type");
            string encoding = Get(stream, "codec_name");
            if (type == "video" && width == 0)
            {
                if (stream.TryGetProperty("disposition", out var flags) && Get(flags, "attached_pic") == "1") continue;
                width = stream.GetProperty("width").GetInt32();
                height = stream.GetProperty("height").GetInt32();
                codec = encoding;
                if (stream.TryGetProperty("side_data_list", out var sides) &&
                    sides.EnumerateArray().Any(s => int.TryParse(Get(s, "rotation"), out int rotation) && rotation % 180 != 0))
                    (width, height) = (height, width);
            }
            if (type is not ("audio" or "subtitle")) continue;
            string lang = "", title = "";
            if (stream.TryGetProperty("tags", out var tags))
                (lang, title) = (Get(tags, "language"), Get(tags, "title"));
            (type == "audio" ? audio : subtitles).Add(new Track(stream.GetProperty("index").GetInt32(), encoding, lang, title));
        }
        if (width <= 0 || height <= 0) throw new InvalidDataException("Không tìm thấy luồng hình ảnh hợp lệ.");
        return new VideoInfo((long)Math.Round(seconds * 1000), width, height, codec, [.. audio], [.. subtitles]);
    }

    private static string Get(JsonElement obj, string name) =>
        obj.TryGetProperty(name, out var field) ? field.ToString() : "";

    public async Task<Cue[]> RecognizeAsync(string video, VideoInfo info, RecognitionOptions options, string cacheDir,
        IProgress<JobProgress>? progress, CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        video = NativeTool.LocalPath(video);
        Cue[]? cues = null;
        if (!string.IsNullOrWhiteSpace(options.SubtitlePath))
        {
            string path = NativeTool.LocalPath(options.SubtitlePath);
            string extension = Path.GetExtension(path).ToLowerInvariant();
            if (extension is not (".srt" or ".ass")) throw new InvalidDataException("Chỉ hỗ trợ SRT/ASS.");
            cues = await SubtitleFile.ReadAsync(path, extension[1..], ct).ConfigureAwait(false);
        }
        else if (options.SubtitleIndex is int index)
        {
            var track = info.Subtitles.SingleOrDefault(s => s.Index == index);
            if (track?.Codec is not ("ass" or "ssa" or "subrip" or "mov_text" or "webvtt" or "text"))
                throw new InvalidDataException("Chọn track phụ đề văn bản hoặc nhận diện từ âm thanh.");
            using var scratch = new ScratchDirectory();
            await NativeTool.FfmpegAsync([.. NativeTool.LocalInput, "-i", video, "-map", $"0:{index}",
                "-c:s", "srt", "track.srt"], ct, scratch.Path).ConfigureAwait(false);
            cues = await SubtitleFile.ReadAsync(Path.Combine(scratch.Path, "track.srt"), $"track:{index}", ct).ConfigureAwait(false);
            if (cues.Count(c => SubtitleFile.Han().IsMatch(c.Chinese)) * 2 < cues.Length)
                throw new InvalidDataException("Track chứa quá ít chữ Hán. Chọn nguồn khác hoặc dùng Whisper.");
        }
        if (cues != null) SubtitleFile.Validate(cues, info.DurationMs, false);
        if (cues == null || options.CheckCoverage)
        {
            if (!info.Audio.Any(t => t.Index == options.AudioIndex))
                throw new InvalidDataException(cues == null
                    ? "Chọn luồng âm thanh tiếng Trung hoặc nhập SRT/ASS."
                    : "Chọn luồng âm thanh tiếng Trung hoặc tắt kiểm tra độ đầy đủ.");
            var speech = await WhisperRecognition.RunAsync(video, info.DurationMs, options, NativeTool.LocalPath(cacheDir), progress, ct)
                .ConfigureAwait(false);
            if (cues == null) cues = speech;
            else
            {
                int originalCount = cues.Length;
                cues = SourceFusion.Merge(cues, speech, info.DurationMs, ct);
                progress?.Report(new JobProgress("Đối chiếu âm thanh", speech.Length, speech.Length,
                    $"Bổ sung {cues.Length - originalCount} câu, {cues.Count(c => c.Issue.Length > 0)} câu cần rà soát"));
            }
            SubtitleFile.Validate(cues, info.DurationMs, false);
        }
        progress?.Report(new JobProgress("Đã nhận diện", cues.Length, cues.Length));
        return cues;
    }

    public async Task ExportAsync(string video, Cue[] cues, string destination, RenderOptions options, CancellationToken ct)
    {
        ct.ThrowIfCancellationRequested();
        video = NativeTool.LocalPath(video);
        destination = NativeTool.LocalPath(destination);
        if (File.Exists(destination) || destination.Equals(video, StringComparison.OrdinalIgnoreCase))
            throw new IOException("Chọn tên tệp mới. Không ghi đè video hoặc kết quả đã có.");
        if (options.FontSize is < 18 or > 64 || options.MaskPercent is < 0 or > 40)
            throw new ArgumentOutOfRangeException(nameof(options), "Cỡ chữ từ 18–64, dải che từ 0–40%.");
        string extension = Path.GetExtension(destination).ToLowerInvariant();
        if (extension is not (".mp4" or ".mkv" or ".ass" or ".srt"))
            throw new ArgumentException("Chọn đuôi .srt, .ass, .mp4 hoặc .mkv.");
        var info = await ProbeAsync(video, ct).ConfigureAwait(false);
        SubtitleFile.Validate(cues, info.DurationMs, true);
        string text = SubtitleFile.Format(cues, info, options, extension != ".srt");
        string partial = Path.Combine(Path.GetDirectoryName(destination)!, $".partial-{Guid.NewGuid():N}{extension}");
        try
        {
            if (extension is ".srt" or ".ass")
                await File.WriteAllTextAsync(partial, text, ct).ConfigureAwait(false);
            else
            {
                using var scratch = new ScratchDirectory();
                await File.WriteAllTextAsync(Path.Combine(scratch.Path, "sub.ass"), text, ct).ConfigureAwait(false);
                await RenderAsync(video, partial, extension == ".mkv", options, scratch.Path, ct).ConfigureAwait(false);
                var rendered = await ProbeAsync(partial, ct).ConfigureAwait(false);
                if (rendered.Audio.Length != info.Audio.Length || extension == ".mkv" && rendered.Subtitles.Length != 1 ||
                    Math.Abs(rendered.DurationMs - info.DurationMs) > 1500)
                    throw new InvalidDataException("Video xuất có thời lượng hoặc số luồng bất thường.");
            }
            ct.ThrowIfCancellationRequested();
            File.Move(partial, destination);
        }
        finally { File.Delete(partial); }
    }

    private static async Task RenderAsync(string video, string output, bool soft, RenderOptions options, string folder, CancellationToken ct)
    {
        string[] input = [.. NativeTool.LocalInput, "-i", video];
        string[] streams = ["-map", "0:V:0", "-map", "0:a?"];
        if (soft)
        {
            await NativeTool.FfmpegAsync([.. input, "-i", "sub.ass", .. streams,
                "-map", "1:s:0", "-c", "copy", "-metadata:s:s:0", "language=vie",
                "-disposition:s:0", "default", output], ct, folder).ConfigureAwait(false);
            return;
        }
        string filter = options.MaskPercent == 0 ? "" :
            $"drawbox=x=0:y=ih*(100-{options.MaskPercent})/100:w=iw:h=ih:color=black:t=fill,";
        filter += "ass=sub.ass,pad=ceil(iw/2)*2:ceil(ih/2)*2";
        Task Encode(string[] encoder) => NativeTool.FfmpegAsync([.. input, .. streams, "-vf", filter, .. encoder,
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", output], ct, folder);
        if (options.UseGpu)
        {
            try
            {
                await Encode(["-c:v", "h264_nvenc", "-preset", "p5", "-cq", "19", "-b:v", "0"]).ConfigureAwait(false);
                return;
            }
            catch (NativeToolException) { File.Delete(output); }
        }
        await Encode(["-c:v", "libx264", "-crf", "19", "-preset", "medium"]).ConfigureAwait(false);
    }
}
