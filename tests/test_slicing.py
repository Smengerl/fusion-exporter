"""Run: python3 tests/test_slicing.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'commands'))
import slicing  # noqa: E402


def fails(call):
    try:
        call()
    except ValueError:
        return True
    return False


data = slicing.change({}, {'settings': {'wall_loops': 3}, 'supports': 'accepted', 'notes': 'a\r\nb'})
assert data == {'supports': 'accepted', 'notes': 'a\nb', 'settings': {'wall_loops': '3'}}
assert slicing.change(data, {'settings': {'wall_loops': ''}, 'supports': 'open', 'notes': ''}) == {}
assert fails(lambda: slicing.change({}, {'settings': {'wall_lops': '3'}}))
assert fails(lambda: slicing.change({}, {'supports': 'yes'}))
assert slicing.load('nonsense') == {} and slicing.load('[1]') == {}

notes = 'Über | Kante *nicht* stützen\n\n```\n' + slicing.END
text = slicing.table([{'name': 'a|b', 'qty': 2, 'slicing': {'notes': notes, 'settings': {'wall_loops': '3'}}},
                      {'name': 'plain', 'qty': 1}])
assert '| a\\|b | 2 | – | `wall_loops=3` |' in text and '| plain | 1 | – | – |' in text
assert '> Über | Kante *nicht* stützen  ' in text and slicing.END not in text

with tempfile.TemporaryDirectory() as folder:
    file = Path(folder, 'bom.md')
    file.write_bytes(f'before\r\n{slicing.START}\r\nold\r\n{slicing.END}\r\nafter\r\n'.encode())
    slicing.check_parts_list(str(file))
    slicing.write_parts_list(str(file), [{'name': 'x', 'qty': 1}])
    result = file.read_bytes().decode()
    assert result.startswith('before\r\n') and result.endswith('after\r\n') and 'old' not in result
    assert '\n' not in result.replace('\r\n', '')
    slicing.write_parts_list(str(Path(folder, 'new.md')), [])
    file.write_text('no markers')
    assert fails(lambda: slicing.check_parts_list(str(file)))
    assert fails(lambda: slicing.check_parts_list('relative.md'))
shown = slicing.common([{'notes': 'a', 'settings': {'wall_loops': '3', 'brim_type': 'no_brim'}},
                        {'notes': 'b', 'settings': {'wall_loops': '3'}}])
assert shown == {'notes': slicing.DIFFERS, 'set:wall_loops': '3', 'set:brim_type': slicing.DIFFERS}
assert slicing.edits(shown, shown) == {}
assert slicing.edits(shown, {**shown, 'set:wall_loops': '', 'supports': 'none'}) == {
    'supports': 'none', 'settings': {'wall_loops': ''}}
assert slicing.edits({'set:wall_loops': '3'}, {}) == {'settings': {'wall_loops': ''}}
print('ok')
