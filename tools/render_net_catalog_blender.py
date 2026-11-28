"""Neutral Server16 renders of complete goalpost library meshes."""
import bpy, json, sys
from pathlib import Path
from mathutils import Vector

root=Path(sys.argv[sys.argv.index('--')+1])
jobs=json.loads((root/'ModCarrerMode/runtime/net-preview-build/catalog/models.json').read_text())
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=12;scene.cycles.use_denoising=True
scene.render.resolution_x=640;scene.render.resolution_y=360;scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGB';scene.world.color=(.3,.35,.4)
scene.view_settings.view_transform='AgX'
def material(name,color):
 m=bpy.data.materials.new(name);m.use_nodes=True;p=m.node_tree.nodes.get('Principled BSDF');p.inputs['Base Color'].default_value=(*color,1);p.inputs['Roughness'].default_value=.5;return m
white=material('Goal frame',(.8,.82,.84));metal=material('Support poles',(.3,.36,.4));grass=material('Neutral pitch',(.027,.105,.07))
bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,-.06));bpy.context.object.data.materials.append(grass)
for location,power,size in [((1,-4,9),1800,9),((-8,3,6),1300,7)]:
 bpy.ops.object.light_add(type='AREA',location=location);light=bpy.context.object;light.data.energy=power;light.data.shape='DISK';light.data.size=size;light.rotation_euler=(Vector((0,0,1.3))-light.location).to_track_quat('-Z','Y').to_euler()
bpy.ops.object.camera_add(location=(8.8,-11.5,5.3));camera=bpy.context.object;camera.rotation_euler=(Vector((0,.7,1.25))-camera.location).to_track_quat('-Z','Y').to_euler();camera.data.type='ORTHO';camera.data.ortho_scale=10.9;scene.camera=camera
for job in jobs:
 objects=[]
 for part in json.loads(Path(job['parts']).read_text()):
  pos=part['positions'];vertices=[(-pos[i+2]/100,-pos[i]/100,pos[i+1]/100) for i in range(0,len(pos),3)];ids=part['indices'];mesh=bpy.data.meshes.new(part['name']);mesh.from_pydata(vertices,[],[ids[i:i+3] for i in range(0,len(ids),3)]);mesh.update();obj=bpy.data.objects.new(job['key'],mesh);scene.collection.objects.link(obj)
  support='netsupport' in part['name'];obj.data.materials.append(metal if support else white)
  # FIFA places the template support submesh behind the frame using its net
  # depth. This neutral preview uses a representative two-metre depth.
  if support:obj.location.y=2-(min(v[1] for v in vertices)+max(v[1] for v in vertices))*.5
  for face in mesh.polygons:face.use_smooth=True
  objects.append(obj)
 scene.render.filepath=job['output'];bpy.ops.render.render(write_still=True);print('MODEL_RENDERED',job['key'],flush=True)
 for obj in objects:
  mesh=obj.data;bpy.data.objects.remove(obj,do_unlink=True);bpy.data.meshes.remove(mesh)
