"""Rebuild one edition with the common crash/scoreboard fixes, retaining its own UI."""
import argparse, hashlib, json, struct, zlib
import sys
from pathlib import Path
from PyInstaller.archive.readers import CArchiveReader
from PyInstaller.archive.writers import CArchiveWriter
sys.path.insert(0,str(Path(__file__).resolve().parent))
from build_frontend_server_update import build

ROOT=Path(__file__).resolve().parents[1]
METHODS=('__init__','_apply_main_localization','_build_ui','_apply_module_labels','_build_modules_card',
         '_load_module_states','module_enabled','_on_module_toggle','launch_fifa','poll_process',
         'apply_all_runtime','on_close','_retry_close')

def build_edition(server,output,overlay):
    identity={};exec((ROOT/'server16_py/__init__.py').read_bytes(),identity)
    goat=identity['EDITION_ID']=='goat-v2'
    previous=CArchiveReader(str(server));pyz=previous.open_embedded_archive('PYZ.pyz')
    modules=['server16_py','server16_py.app','server16_py.asset_runtime','server16_py.memory_access',
             'server16_py.native_feature_switch','server16_py.startup_diagnostics','server16_py.edition_runtime',
             'server16_py.presentation_assets','server16_py.build_check']
    methods=list(METHODS)
    if goat:
        modules.append('server16_py.adboards_runtime');methods.append('_restore_native_runtime_assets')
    else:modules.append('server16_py.stadium_runtime')
    remove=[] if goat else [name for name in pyz.toc if name.startswith('server16_py.') and 'adboard' in name.casefold()]
    output=Path(output).resolve();temp=output.with_name(output.stem+'.python.exe')
    report=build(server,temp,modules,allow_new=True,function_overrides={'server16_py.app':['Server16App.'+name for name in methods]},remove_modules=remove)
    archive=CArchiveReader(str(temp));original=temp.read_bytes()
    replacements={'bin\\cgfs16_overlay.dll':Path(overlay).read_bytes()}
    for language in ('en','pt','es'):
        name=f'server16_py\\locales\\{language}.json'
        catalog=json.loads(archive.extract(name));updated=json.loads((ROOT/f'server16_py/locales/{language}.json').read_text('utf8'))
        catalog['module.var_opening']=updated['module.var_opening']
        replacements[name]=(json.dumps(catalog,ensure_ascii=False,indent=2)+'\n').encode('utf8')
    cookie=struct.unpack(CArchiveWriter._COOKIE_FORMAT,original[-CArchiveWriter._COOKIE_LENGTH:])
    packed=bytearray();toc=[]
    for name,(offset,length,unpacked,compressed,kind) in archive.toc.items():
        chunk=original[archive._start_offset+offset:archive._start_offset+offset+length]
        if name in replacements:
            data=replacements[name];unpacked=len(data);chunk=zlib.compress(data,9) if compressed else data
        toc.append((len(packed),len(chunk),unpacked,compressed,kind,name));packed.extend(chunk)
    for option in archive.options:toc.append((0,0,0,0,'o',option))
    table=CArchiveWriter._serialize_toc(toc)
    tail=struct.pack(CArchiveWriter._COOKIE_FORMAT,cookie[0],len(packed)+len(table)+CArchiveWriter._COOKIE_LENGTH,len(packed),len(table),cookie[4],cookie[5])
    output.write_bytes(original[:archive._start_offset]+packed+table+tail)
    result=CArchiveReader(str(output))
    assert result.toc.keys()==archive.toc.keys()
    for name in archive.toc:assert result.extract(name)==replacements.get(name,archive.extract(name)),name
    report.update(edition=identity['EDITION_ID'],version=identity['__version__'],output=str(output),
                  sha256=hashlib.sha256(output.read_bytes()).hexdigest(),base_sha256=hashlib.sha256(Path(server).read_bytes()).hexdigest())
    output.with_suffix('.build.json').write_text(json.dumps(report,indent=2),encoding='utf8')
    return report

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for option in ('server','output','overlay'):parser.add_argument('--'+option,type=Path,required=True)
    args=parser.parse_args();print(json.dumps(build_edition(args.server,args.output,args.overlay),indent=2))
