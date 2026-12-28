using VietsubStudio.Infrastructure;

namespace VietsubStudio.Tests;

public sealed class HardwareTests
{
    [Fact]
    public async Task ReportCoversCpuFallbackWithoutDisclosingPaths()
    {
        string report = await HardwareProbe.InspectAsync(default);
        Assert.Contains("RAM khả dụng", report);
        Assert.Contains("Ổ tạm còn", report);
        Assert.Contains("NVIDIA", report);
        Assert.Contains("whisper", report);
        Assert.Contains("h264_nvenc", report);
        Assert.Contains("libx264", report);
        Assert.Contains("CPU", report);
        Assert.DoesNotContain(Path.GetTempPath(), report);
        Assert.DoesNotContain(Environment.SystemDirectory, report);
    }

    [Fact]
    public async Task CancelledProbeDoesNotStartInspection() =>
        await Assert.ThrowsAnyAsync<OperationCanceledException>(
            () => HardwareProbe.InspectAsync(new CancellationToken(canceled: true)));
}
