"""Presets shared by the PyAV monitor and the FFmpeg timeline renderer."""

EFFECTS = {
    'none': ('Gốc', '#7485a5'),
    'warm': ('Tông ấm', '#ba6740'),
    'cool': ('Tông lạnh', '#326cc4'),
    'mono': ('Đơn sắc', '#5e6380'),
    'blur': ('Làm mờ', '#7956bb'),
}
_BALANCE = {'warm': (.08, -.07, .10, -.08), 'cool': (-.06, .09, -.10, .10)}


def filters(effect, strength=100):
    if not isinstance(effect, str) or effect not in EFFECTS:
        raise ValueError('Hiệu ứng clip không được hỗ trợ.')
    if type(strength) is not int or not 0 <= strength <= 100:
        raise ValueError('Cường độ phải là số nguyên từ 0 đến 100.')
    if effect == 'none' or strength == 0:
        return ()
    level = strength / 100
    if effect == 'mono':
        return (('hue', f's={1 - level:.2f}'),)
    if effect == 'blur':
        return (('gblur', f'sigma={9 * level:.2f}'),)
    args = ':'.join(f'{key}={value * level:.4f}'
                    for key, value in zip(('rs', 'bs', 'rm', 'bm'), _BALANCE[effect]))
    return (('colorbalance', args),)
