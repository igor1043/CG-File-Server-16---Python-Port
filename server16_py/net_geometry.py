"""Native animated net shape presets, independent from frame and weave assets.

The values use the existing Server16 net chains and local stadium profiles:
Maracana (veil) and Stamford Bridge (box). No global rna.ini/DB changes.
"""
import math
import struct
from .net_customization import NetProfiles, scope_for_app

PRESETS = {
    'veil': (1094494011, 1084000642, 0, 1),
    'box': (1086494011, 1086038976, 4, 0),
}
FIELDS = ('NTDP','NTCP','NTRI','NTTR')

def context(app):
    return (getattr(app,'_kickoff_generation',None),str(app.HID),str(app.AID))

def restore(app):
    state=getattr(app,'_net_geometry_state',None)
    if not state:return
    app._net_geometry_state=None
    memory=app.memory
    if state['process']!=(memory.process_id,memory.base_module) or not memory.is_open():return
    try:
        addresses=tuple(memory.resolve_pointer(app.offsets.ORINETDEPTHBASE,getattr(app.offsets,field)) for field in FIELDS)
        # Never write an old snapshot into a different net allocation, or undo
        # values that FIFA/another profile has already replaced.
        if addresses!=state['addresses'] or tuple(memory.read_uint32(at) for at in addresses)!=state['values']:return
        for at,value in zip(addresses,state['before']):memory.write_process_memory(at,struct.pack('<I',value))
    except Exception as error:app.log('Net geometry restore unavailable; native values retained',error)

def before_stadium(app):
    state=getattr(app,'_net_geometry_state',None)
    if state and state['context']!=context(app):restore(app)

def apply_for_app(app):
    """True means the explicit shape was applied; False keeps the INI flow."""
    try:
        selected=None;key=''
        if app.module_enabled('StadiumNet'):
            key,title,_=scope_for_app(app)
            if not app.settings_ini.key_exists(app.TOURROUNDID,'exclude'):
                selected=NetProfiles(app.exedir).choice(key,app=app,title=title).shape
        memory=app.memory
        addresses=tuple(memory.resolve_pointer(app.offsets.ORINETDEPTHBASE,getattr(app.offsets,field)) for field in FIELDS) if selected else ()
        state=getattr(app,'_net_geometry_state',None)
        if state and selected and state['process']==(memory.process_id,memory.base_module) and state['context']==context(app) and state['key']==key and state['values']==PRESETS[selected] and state['addresses']==addresses and tuple(memory.read_uint32(at) for at in addresses)==state['values']:
            return True
        restore(app)
        if not selected:return False
        before=tuple(memory.read_uint32(at) for at in addresses)
        depths=[struct.unpack('<f',struct.pack('<I',value))[0] for value in before[:2]]
        if not all(math.isfinite(v) and .1<=v<=100 for v in depths) or not 0<=before[2]<=47 or before[3] not in (0,1):
            raise ValueError('Native net parameters are not ready')
        values=PRESETS[selected];written=[]
        try:
            for at,value,old in zip(addresses,values,before):
                written.append((at,old));memory.write_process_memory(at,struct.pack('<I',value))
            if tuple(memory.read_uint32(at) for at in addresses)!=values:raise ValueError('Net shape write was not confirmed')
        except Exception:
            for at,old in reversed(written):memory.write_process_memory(at,struct.pack('<I',old))
            raise
        app._net_geometry_state={'process':(memory.process_id,memory.base_module),'context':context(app),'key':key,'addresses':addresses,'before':before,'values':values}
        app.log(f'Applied native net shape {selected} for {key}')
        return True
    except Exception as error:
        restore(app)
        app.log('Net shape could not be applied; existing stadium profile retained',error)
        return False
