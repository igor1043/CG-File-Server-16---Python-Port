"""Render the installed FIFA goal frames and native square/hexagonal textures."""
import bpy, json, math, sys
from pathlib import Path
from mathutils import Vector

root=Path(sys.argv[sys.argv.index('--')+1])
source=root/'ModCarrerMode/runtime/net-preview-build'
output=root/'FSW/Images/Goalnets';output.mkdir(parents=True,exist_ok=True)
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=8
scene.cycles.use_denoising=True
scene.render.resolution_x=640;scene.render.resolution_y=360;scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGB'
scene.world.color=(.3,.35,.4)
scene.view_settings.view_transform='AgX'
def material(name,color):
 m=bpy.data.materials.new(name);m.diffuse_color=(*color,1);m.use_nodes=True
 p=m.node_tree.nodes.get('Principled BSDF');p.inputs['Base Color'].default_value=(*color,1);p.inputs['Roughness'].default_value=.55
 return m
white=material('Native white frame',(.8,.82,.84));grass=material('Pitch',(.027,.105,.07))
bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,-.025));bpy.context.object.data.materials.append(grass)
for location,power,size in [((1,-4,9),1800,9),((-8,3,6),1300,7)]:
 bpy.ops.object.light_add(type='AREA',location=location);light=bpy.context.object;light.data.energy=power;light.data.shape='DISK';light.data.size=size;light.rotation_euler=(Vector((0,0,1.3))-light.location).to_track_quat('-Z','Y').to_euler()
bpy.ops.object.camera_add(location=(8.8,-11.5,5.3));camera=bpy.context.object;camera.rotation_euler=(Vector((0,.65,1.1))-camera.location).to_track_quat('-Z','Y').to_euler();camera.data.type='ORTHO';camera.data.ortho_scale=10.8;scene.camera=camera
frames=[]
for goal in range(2):
 parts=json.loads((source/f'goalpost_{goal}.rx3.json').read_text());objects=[]
 for part in parts:
  if 'netsupport' in part['name']:continue
  pos=part['positions'];vertices=[(-pos[i+2]/100,-pos[i]/100,pos[i+1]/100) for i in range(0,len(pos),3)];ids=part['indices'];mesh=bpy.data.meshes.new(part['name']);mesh.from_pydata(vertices,[],[ids[i:i+3] for i in range(0,len(ids),3)]);mesh.update();obj=bpy.data.objects.new(f'Frame {goal}',mesh);scene.collection.objects.link(obj);obj.data.materials.append(white)
  for poly in mesh.polygons:poly.use_smooth=True
  objects.append(obj)
 frames.append(objects)
net=bpy.data.materials.new('Native net weave and color');net.use_nodes=True;n=net.node_tree.nodes;links=net.node_tree.links;n.clear()
out=n.new('ShaderNodeOutputMaterial');mix=n.new('ShaderNodeMixShader');trans=n.new('ShaderNodeBsdfTransparent');diff=n.new('ShaderNodeBsdfPrincipled');diff.inputs['Roughness'].default_value=.8
weave=n.new('ShaderNodeTexImage');color=n.new('ShaderNodeTexImage');uv=n.new('ShaderNodeUVMap');uv.uv_map='weave';uvcolor=n.new('ShaderNodeUVMap');uvcolor.uv_map='color'
multiply=n.new('ShaderNodeMixRGB');multiply.blend_type='MULTIPLY';multiply.inputs[0].default_value=1
links.new(uv.outputs['UV'],weave.inputs['Vector']);links.new(uvcolor.outputs['UV'],color.inputs['Vector']);links.new(weave.outputs['Color'],multiply.inputs[1]);links.new(color.outputs['Color'],multiply.inputs[2]);links.new(multiply.outputs[0],diff.inputs['Base Color']);links.new(weave.outputs['Alpha'],mix.inputs[0]);links.new(trans.outputs[0],mix.inputs[1]);links.new(diff.outputs[0],mix.inputs[2]);links.new(mix.outputs[0],out.inputs[0])
surfaces=[([(-3.66,2.1,0),(3.66,2.1,0),(3.66,1.6,2.44),(-3.66,1.6,2.44)],(33,11)),([(-3.66,0,2.44),(3.66,0,2.44),(3.66,1.6,2.44),(-3.66,1.6,2.44)],(33,8)),([(-3.66,0,0),(-3.66,2.1,0),(-3.66,1.6,2.44),(-3.66,0,2.44)],(9,11)),([(3.66,0,0),(3.66,0,2.44),(3.66,1.6,2.44),(3.66,2.1,0)],(9,11))]
for vertices,tiles in surfaces:
 mesh=bpy.data.meshes.new('Net surface');mesh.from_pydata(vertices,[],[(0,1,2,3)]);mesh.update();obj=bpy.data.objects.new('Net',mesh);scene.collection.objects.link(obj);mesh.materials.append(net);a=mesh.uv_layers.new(name='weave');b=mesh.uv_layers.new(name='color')
 for loop,coord in zip(mesh.loops,[(0,0),(tiles[0],0),tiles,(0,tiles[1])]):a.data[loop.index].uv=coord
 for loop in mesh.loops:
  v=vertices[loop.vertex_index];b.data[loop.index].uv=((v[0]+3.66)/7.32,v[2]/2.44)
for pattern in range(2):
 weave.image=bpy.data.images.load(str(source/f'goalnet_{pattern}_goalnet_cm.png'),check_existing=True)
 for goal in range(2):
  for i,objects in enumerate(frames):
   for obj in objects:obj.hide_render=i!=goal
  for netcolor in range(37):
   destination=output/f'mesh_{pattern}_goal_{goal}_color_{netcolor}.png'
   if destination.exists():continue
   color.image=bpy.data.images.load(str(source/f'colors/{netcolor}.png'),check_existing=True);scene.render.filepath=str(destination);bpy.ops.render.render(write_still=True)
   print('NET_PREVIEW',pattern,goal,netcolor,flush=True)
