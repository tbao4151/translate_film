namespace VietsubStudio.App;

internal enum StartAction { Follow, Wait, Retry }

// Do not let an initial stale player clock replace the selected subtitle time.
internal sealed class PlaybackStart
{
    private long _target, _started;
    private bool _retried;

    public void Arm(long targetMs, long nowMs)
    {
        _target = targetMs;
        _started = nowMs;
        _retried = false;
    }

    public StartAction Observe(long actualMs, long nowMs)
    {
        var elapsed = nowMs - _started;
        if (_target == 0 || elapsed >= 1200 || actualMs > _target + 40)
        {
            _target = 0;
            return StartAction.Follow;
        }
        if (actualMs >= _target - 60) return StartAction.Wait;
        if (_retried || elapsed < 100) return StartAction.Wait;
        _retried = true;
        return StartAction.Retry;
    }
}
