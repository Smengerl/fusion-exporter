#!/usr/bin/env python3
"""Control the AutoExporter from the command line.

Talks to the MCP server built into Fusion (Preferences > General > API > Fusion MCP Server), which runs
api.py inside the running Fusion. Fusion must be open with the design active. Prints JSON.
Exit code: 0 ok, 1 error, 2 wrong arguments.
"""
import argparse
import json
import os
import socket
import sys
import tempfile
import urllib.request
from pathlib import Path

URL = os.environ.get('FUSION_MCP_URL', 'http://127.0.0.1:27182/mcp')
TIMEOUT = 3600  # seconds for one call, renderings take long

# Runs inside Fusion. Loads this folder as a package, freshly each time, independent of the running add-in.
SCRIPT = '''
import importlib, importlib.util, json, re, sys
import adsk.core

def run(_context):
    try:
        answer = {{'result': call()}}
    except Exception as e:
        write({{'error': str(e) or repr(e)}})
        raise  # Fusion rolls back a failed script
    write(answer)

def write(answer):
    with open({answer!r}, 'w', encoding='utf-8') as file:
        json.dump(answer, file)

def call():
    expected = {document!r}
    if expected:  # checked in the same script run, so nobody can switch the document in between
        active = adsk.core.Application.get().activeDocument.name
        if expected not in (active, re.sub(r' [vV][0-9]+$', '', active)):
            raise RuntimeError('Active document is "' + active + '", expected "' + expected + '"')
    name = 'autoexporter_cli'
    for module in [m for m in sys.modules if m == name or m.startswith(name + '.')]:
        del sys.modules[module]
    spec = importlib.util.spec_from_loader(name, None, is_package=True)
    spec.submodule_search_locations = [{root!r}]
    sys.modules[name] = importlib.util.module_from_spec(spec)
    api = importlib.import_module(name + '.api')
    return api.{function}(**json.loads({arguments!r}))
'''


class Mcp:
    def __init__(self, url):
        self.url, self.session, self.id = url, None, 0
        self.request('initialize', {'protocolVersion': '2025-06-18', 'capabilities': {},
                                    'clientInfo': {'name': 'fusion-export', 'version': '1'}})
        self.request('notifications/initialized', notification=True)

    def request(self, method, params=None, notification=False):
        message = {'jsonrpc': '2.0', 'method': method, 'params': params or {}}
        if not notification:
            self.id += 1
            message['id'] = self.id
        headers = {'Content-Type': 'application/json', 'Accept': 'application/json, text/event-stream'}
        if self.session:
            headers['MCP-Session-Id'] = self.session
        request = urllib.request.Request(self.url, json.dumps(message).encode(), headers)
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            self.session = response.headers.get('MCP-Session-Id') or self.session
            body = response.read().decode()
        if notification:
            return None
        if body.lstrip().startswith(('event:', 'data:')):  # server-sent events
            events = [json.loads(line[5:]) for line in body.splitlines() if line.startswith('data:')]
            answer = next(e for e in events if e.get('id') == self.id)
        else:
            answer = json.loads(body)
        if 'error' in answer:
            raise RuntimeError(answer['error'].get('message', answer['error']))
        return answer['result']


def call(function: str, arguments: dict, read_only: bool = False, document: str = None):
    """Run api.<function>(**arguments) in Fusion and return its result."""
    with tempfile.TemporaryDirectory() as folder:
        # The answer comes back in a file: Fusion sometimes stops returning printed text until it is restarted.
        answer = Path(folder, 'answer.json')
        script = SCRIPT.format(root=str(Path(__file__).resolve().parent), answer=str(answer),
                               function=function, document=document, arguments=json.dumps(arguments))
        result = Mcp(URL).request('tools/call', {
            'name': 'fusion_mcp_execute',
            'arguments': {'featureType': 'script', 'object': {'script': script, 'readOnly': read_only}}})
        if answer.exists():
            data = json.loads(answer.read_text(encoding='utf-8'))
            if 'error' in data:
                raise RuntimeError(data['error'])
            return data['result']
    text = '\n'.join(c.get('text', '') for c in result.get('content', []))
    try:
        text = json.loads(text).get('message') or text
    except (ValueError, AttributeError):
        pass
    raise RuntimeError(text or json.dumps(result))


def main():
    parser = argparse.ArgumentParser(description='Control the Fusion AutoExporter from the command line.')
    parser.add_argument('--doc', help='fail unless this design is the active one (put before the command)')
    commands = parser.add_subparsers(dest='command', required=True)

    p = commands.add_parser('parts', help='list the parts and their print bed faces')
    p.add_argument('--faces', type=int, default=0, metavar='N', help='also list the N largest planar faces per part')

    p = commands.add_parser('bom', help='list what the model consists of, to check a parts list against it')
    p.add_argument('--assembly', metavar='NAME', help='count one unit of this assembly instead of the whole design')

    p = commands.add_parser('mark', help='set the print bed face of a part')
    p.add_argument('part', nargs='?', help='part name, together with --down')
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--down', choices=['+x', '-x', '+y', '-y', '+z', '-z'],
                       help='model direction that points to the bed (write --down=-z)')
    group.add_argument('--face', help='face token from "parts --faces"')
    p.add_argument('--save', action='store_true', help='save the design afterwards (new version)')

    p = commands.add_parser('unmark', help='remove the print bed face of a part')
    p.add_argument('part')
    p.add_argument('--save', action='store_true')

    for name, help_text in (('exclude', 'do not print these parts'), ('include', 'print these parts again')):
        p = commands.add_parser(name, help=help_text)
        p.add_argument('names', nargs='+', metavar='PART')
        p.add_argument('--save', action='store_true')

    commands.add_parser('save', help='save the design (new version)')

    p = commands.add_parser('slicing', help='show or change the slicer settings and print notes of a part')
    p.add_argument('--part', required=True)
    p.add_argument('--set', action='append', metavar='KEY=VALUE', help='slicer setting, repeatable; KEY= removes it')
    for flag, help_text in (('filament', 'filament'), ('process', 'process profile'), ('reason', 'why it differs'),
                            ('notes', 'free text, several lines; "" removes it')):
        p.add_argument(f'--{flag}', help=help_text)
    p.add_argument('--supports', choices=['open', 'accepted', 'none'])
    p.add_argument('--thin-walls', choices=['open', 'accepted'])
    p.add_argument('--clear', action='store_true', help='remove everything stored, before the other options')
    p.add_argument('--save', action='store_true')

    commands.add_parser('views', help='list the named views and what they hide')
    p = commands.add_parser('view', help='define or update a named view (camera and visibility as on screen)')
    p.add_argument('name')
    p.add_argument('--keep', action='store_true',
                   help='keep the stored camera and visibility of the view, only apply --hide and --show')
    p.add_argument('--hide', action='append', metavar='NAME', help='component, occurrence or root body (repeatable)')
    p.add_argument('--show', action='append', metavar='NAME', help='like --hide, the other way round')
    p.add_argument('--save', action='store_true')

    p = commands.add_parser('export', help='export STL files and pictures')
    p.add_argument('--out', required=True, help='export folder')
    what = p.add_mutually_exclusive_group()
    what.add_argument('--marked', action='store_const', const='marked', dest='select',
                      help='only parts with a print bed face')
    what.add_argument('--visible', action='store_const', const='visible', dest='select',
                      help='only visible parts instead of all parts to print')
    what.add_argument('--part', action='append', dest='only', metavar='NAME',
                      help='only this part (repeatable, no assembly pictures)')
    for flag, help_text in (('stl', 'STL files'), ('png', 'part pictures'), ('zsb', 'assembly pictures'),
                            ('full', 'picture of the full assembly'), ('render', 'renderings of named views')):
        p.add_argument(f'--no-{flag}', action='store_false', dest=flag, help=f'no {help_text}')
    for flag in ('stl-dir', 'png-dir', 'zsb-dir'):
        p.add_argument(f'--{flag}', help='sub folder of --out')
    p.add_argument('--full-name', help='file name of the full assembly picture')
    p.add_argument('--render-dir', help='sub folder of --out')
    p.add_argument('--render-width', type=int)
    p.add_argument('--render-height', type=int)
    p.add_argument('--render-quality', type=int, help='25 to 100, default 75')
    p.add_argument('--render-opaque', action='store_false', dest='render_transparent',
                   help='renderings with background')
    p.add_argument('--no-orient', action='store_false', dest='orient',
                   help='ignore print bed faces: STL and pictures stay in assembly position')
    p.add_argument('--width', type=int)
    p.add_argument('--height', type=int)
    p.add_argument('--parts-list', metavar='FILE',
                   help='Markdown file to write the table of printed parts into, between the marker lines')
    p.add_argument('--visual', choices=['current', 'line_drawing', 'shaded_edges', 'shaded_hidden_edges', 'wireframe', 'shaded_perspective'])
    p.add_argument('--keep-scale', action='store_false', dest='zoom_to_fit', help='one zoom level for all pictures')
    p.add_argument('--transparent', action='store_true', help='pictures without background')

    arguments = {k: v for k, v in vars(parser.parse_args()).items() if v is not None}
    command = arguments.pop('command')
    document = arguments.pop('doc', None)
    if command == 'mark' and 'down' in arguments and 'part' not in arguments:
        parser.error('--down needs a part name')
    if command == 'mark' and 'face' in arguments and 'part' in arguments:
        parser.error('--face already names the face, leave out the part name')
    if 'out' in arguments:
        arguments['out'] = str(Path(arguments['out']).expanduser().resolve())
    save = command != 'save' and arguments.pop('save', False)
    if 'parts_list' in arguments:
        arguments['parts_list'] = str(Path(arguments['parts_list']).expanduser().resolve())

    read_only = command in ('parts', 'views', 'bom')
    if command == 'slicing':
        changes = {k: arguments.pop(k) for k in ('filament', 'process', 'supports', 'thin_walls', 'reason', 'notes')
                   if k in arguments}
        settings = arguments.pop('set', [])
        if any('=' not in item for item in settings):
            parser.error('--set needs KEY=VALUE')
        if settings:
            changes['settings'] = dict(item.split('=', 1) for item in settings)
        arguments['changes'] = changes
        read_only = not (changes or arguments['clear'])
        command = 'slicer_settings'

    if command in ('exclude', 'include'):
        arguments['printable'] = command == 'include'
        command = 'set_printable'

    try:
        result = call(command, arguments, read_only=read_only, document=document)
        if save:
            try:
                result.update(call('save', {}, document=document))
            except Exception:
                print(json.dumps(result, indent=2, ensure_ascii=False))  # the design is already changed
                print('Changed, but NOT saved:', file=sys.stderr)
                raise
    except socket.timeout:
        sys.exit(f'No answer within {TIMEOUT} s. Fusion may still be working on it, check before you retry.')
    except OSError as error:
        sys.exit(f'Fusion MCP server not reachable at {URL}: {error}')
    except RuntimeError as error:
        sys.exit(str(error))
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if result.get('without_print_face'):
        print(f'WARNING: no print bed face, exported in assembly position: {", ".join(result["without_print_face"])}',
              file=sys.stderr)


if __name__ == '__main__':
    main()
