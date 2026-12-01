"""Read-only frozen-build smoke check: no Tk, process attachment or driver install."""
from pathlib import Path
import importlib
import importlib.util
import json
import sys


def run(output):
    from . import __version__, EDITION_ID, NARRATION_PICKER_AVAILABLE
    root=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[1]))
    modules=('sqlite3','numpy','PIL.Image','psutil','server16_py.app','server16_py.club_environment',
             'server16_py.career_context','server16_py.career_options','server16_py.career_retirement_runtime','server16_py.frontend_stadium','server16_py.gamepad_panel',
             'server16_py.stadium_match_assets','server16_py.match_state','server16_py.native_asset_cleanup',
             'server16_py.extra_scenes_panel','server16_py.substitution_audio','server16_py.substitution_events',
             'server16_py.substitution_audio_settings','server16_py.session_logs','server16_py.cache_maintenance','server16_py.session_storage',
             'server16_py.scoreboard_options','server16_py.scoreboard_options_ui',
             'server16_py.net_assets','server16_py.net_settings_panel','server16_py.net_picker','server16_py.net_geometry',
             'server16_py.stadium_details_panel','server16_py.pitch_customization','server16_py.pitch_preview','server16_py.pitch_settings_panel')
    result={'version':__version__,'frozen':bool(getattr(sys,'frozen',False)),'modules':{},'binaries':{},'ok':True}
    result['edition'] = EDITION_ID
    result['narration_picker'] = NARRATION_PICKER_AVAILABLE
    result['custom_adboard_module'] = importlib.util.find_spec('server16_py.adboards_runtime') is not None
    for name in modules:
        try:importlib.import_module(name);result['modules'][name]='ok'
        except Exception as e:result['modules'][name]=str(e);result['ok']=False
    try:
        import struct
        from PIL import Image
        from .net_assets import _encode_texture
        texture=bytearray(32);struct.pack_into('<HH',texture,8,4,4);struct.pack_into('<H',texture,14,1)
        encoded=_encode_texture(Image.new('RGB',(4,4),(128,128,255)),texture,normal=True)
        result['net_mesh_bc5_encoder']=len(encoded)==48 and encoded[5]==7
    except Exception as error:result['net_mesh_bc5_encoder']=str(error)
    result['ok']=result['ok'] and result['net_mesh_bc5_encoder'] is True
    try:
        import numpy as np
        solved=np.linalg.solve(np.array([[2.,0.],[0.,4.]]),np.array([4.,8.]))
        result['pitch_preview_math']=bool(np.allclose(solved,[2.,2.]))
    except Exception as error:result['pitch_preview_math']=str(error)
    result['ok']=result['ok'] and result['pitch_preview_math'] is True
    for name in ('cgfs16_overlay.dll','fifa16_narration.dll','server16_first_person_v14.dll','FifaLibrary16.dll','career_jobs_runtime.dll'):
        p=root/'bin'/name;result['binaries'][name]=p.exists()
        if not p.exists():result['ok']=False
    result['external_overlay_injector_absent']=not (root/'bin/cgfs16_inject.exe').exists()
    from .cache_maintenance import policy_assets
    result['cache_protected_asset_policy_valid']=policy_assets() is not None
    from .cache_maintenance import LIMITS_MIB,maintain
    from .locales_data import LOCALE_CATALOGS
    import tempfile
    with tempfile.TemporaryDirectory(prefix='Server16-storage-selftest-') as directory:
        fixture=Path(directory)
        for relative in ('ModCarrerMode/data','data/sceneassets','runtime'):(fixture/relative).mkdir(parents=True)
        cache=fixture/('ModCarrerMode/runtime/manager_market/texture_cache/'+'a'*64+'.dds')
        cache.parent.mkdir(parents=True);cache.write_bytes(b'rebuildable')
        original=fixture/'ModCarrerMode/data/original.png';original.write_bytes(b'original')
        history=fixture/'ModCarrerMode/data/history.sqlite3';history.write_bytes(b'history')
        report=maintain(fixture,guard=lambda:False,purge=True,record=False)
        result['storage_purge_preserves_originals_and_history']=report.files==1 and not cache.exists() and original.read_bytes()==b'original' and history.read_bytes()==b'history'
    result['storage_button_localized']=all('button.empty_cache_logs' in LOCALE_CATALOGS[key] for key in ('pt','en','es'))
    result['storage_warm_cache_limit_mib']=sum(LIMITS_MIB.values())
    result['ok']=result['ok'] and result['storage_purge_preserves_originals_and_history'] and result['storage_button_localized']
    # Optional installed-asset check. Build only in a temporary directory,
    # including under the frozen interpreter; never replace the game's UI.
    import os
    asset_root=os.environ.get('SERVER16_SELFTEST_ASSET_ROOT')
    if asset_root:
        try:
            from .scoreboard_options_ui import build
            with tempfile.TemporaryDirectory(prefix='Server16-scoreboard-selftest-') as directory:
                fixture=Path(directory);asset_root=Path(asset_root)
                record=build(asset_root,asset_root/'ModCarrerMode/source/native_mods/scoreboard_settings/gamesettings.original.big',fixture/'gamesettings.big',fixture/'catalog.json')
                result['scoreboard_native_ui']=record['original_rows_preserved'] and record.get('scoreboard_selectable') is False and record['crowd_row']==65001
        except Exception as error:result['scoreboard_native_ui']=str(error)
        result['ok']=result['ok'] and result['scoreboard_native_ui'] is True
    result['ok']=result['ok'] and result['cache_protected_asset_policy_valid']
    result['ok']=result['ok'] and result['external_overlay_injector_absent']
    result['gamepad_package_present']=importlib.util.find_spec('vgamepad') is not None
    result['vigem_client_present']=(root/'vgamepad/win/vigem/client/x64/ViGEmClient.dll').exists()
    result['vigem_installer_present']=(root/'vgamepad/win/vigem/install/x64/ViGEmBusSetup_x64.msi').exists()
    result['hidhide_installer_present']=any((root/'bin/HidHide').glob('*.exe'))
    result['ok']=result['ok'] and all(result[key] for key in ('gamepad_package_present','vigem_client_present','vigem_installer_present','hidhide_installer_present'))
    Path(output).write_text(json.dumps(result,indent=2),encoding='utf8')
    return 0 if result['ok'] else 2
