"""Representative native box/veil profiles for the Server16 shape gallery."""
import bpy,json,sys,math
from pathlib import Path
from mathutils import Vector
root=Path(sys.argv[sys.argv.index('--')+1]);source=root/'ModCarrerMode/runtime/net-preview-build'
output=root/'FSW/Images/Goalnets/Shapes';output.mkdir(parents=True,exist_ok=True)
bpy.ops.object.select_all(action='SELECT');bpy.ops.object.delete(use_global=False)
scene=bpy.context.scene;scene.render.engine='CYCLES';scene.cycles.samples=24;scene.cycles.use_denoising=True
scene.render.resolution_x=960;scene.render.resolution_y=540;scene.render.resolution_percentage=100
scene.render.image_settings.file_format='PNG';scene.render.image_settings.color_mode='RGB';scene.world.color=(.3,.35,.4);scene.view_settings.view_transform='AgX'
def material(name,color):
 m=bpy.data.materials.new(name);m.use_nodes=True;p=m.node_tree.nodes.get('Principled BSDF');p.inputs['Base Color'].default_value=(*color,1);p.inputs['Roughness'].default_value=.65;return m
white=material('White frame',(.8,.82,.84));grass=material('Pitch',(.027,.105,.07))
bpy.ops.mesh.primitive_plane_add(size=200,location=(0,0,-.03));bpy.context.object.data.materials.append(grass)
for location,power,size in [((1,-4,9),1800,9),((-8,3,6),1300,7)]:
 bpy.ops.object.light_add(type='AREA',location=location);light=bpy.context.object;light.data.energy=power;light.data.shape='DISK';light.data.size=size;light.rotation_euler=(Vector((0,0,1.3))-light.location).to_track_quat('-Z','Y').to_euler()
bpy.ops.object.camera_add(location=(9,-10.5,5.5));camera=bpy.context.object;camera.rotation_euler=(Vector((0,1.2,1.1))-camera.location).to_track_quat('-Z','Y').to_euler();camera.data.type='ORTHO';camera.data.ortho_scale=11.4;scene.camera=camera
# Original straight front frame; the shape preview illustrates the caimento,
# not a baked combination of every frame/color from the other pickers.
for part in json.loads((source/'goalpost_0.rx3.json').read_text()):
 if not part['name'].startswith('goalpost_post.'):continue
 pos=part['positions'];vertices=[(-pos[i+2]/100,-pos[i]/100,pos[i+1]/100) for i in range(0,len(pos),3)];ids=part['indices'];mesh=bpy.data.meshes.new(part['name']);mesh.from_pydata(vertices,[],[ids[i:i+3] for i in range(0,len(ids),3)]);mesh.update();obj=bpy.data.objects.new(part['name'],mesh);scene.collection.objects.link(obj);mesh.materials.append(white)
 for face in mesh.polygons:face.use_smooth=True
net=bpy.data.materials.new('Native white hex mesh');net.use_nodes=True;n=net.node_tree.nodes;links=net.node_tree.links;n.clear()
out=n.new('ShaderNodeOutputMaterial');mix=n.new('ShaderNodeMixShader');trans=n.new('ShaderNodeBsdfTransparent');diff=n.new('ShaderNodeBsdfPrincipled');diff.inputs['Base Color'].default_value=(.85,.87,.89,1);diff.inputs['Roughness'].default_value=.85
weave=n.new('ShaderNodeTexImage');weave.image=bpy.data.images.load(str(source/'goalnet_1_goalnet_cm.png'));uv=n.new('ShaderNodeUVMap');uv.uv_map='weave'
links.new(uv.outputs['UV'],weave.inputs['Vector']);links.new(weave.outputs['Alpha'],mix.inputs[0]);links.new(trans.outputs[0],mix.inputs[1]);links.new(diff.outputs[0],mix.inputs[2]);links.new(mix.outputs[0],out.inputs[0])
for shape,bottom,top in [('veil',3.59,1.49),('box',1.85,1.79)]:
 objects=[]
 def surface(name,vertices,uvs,faces):
  mesh=bpy.data.meshes.new(name);mesh.from_pydata(vertices,[],faces);mesh.update();obj=bpy.data.objects.new(name,mesh);scene.collection.objects.link(obj);mesh.materials.append(net);layer=mesh.uv_layers.new(name='weave')
  for loop in mesh.loops:layer.data[loop.index].uv=uvs[loop.vertex_index]
  objects.append(obj)
 # Continuous roof/back with a softened transition and extra drape in veil.
 points=[]
 for j in range(33):
  t=j/32
  if t<=.25:y=top*t/.25;z=2.44
  else:
   a=(t-.25)/.75;y=top+(bottom-top)*a;z=2.44*(1-a)
   if shape=='veil':y+=.13*math.sin(math.pi*a)
  points.append((y,z))
 verts=[(x,y,z) for y,z in points for x in (-3.66,3.66)];uvs=[(u*36,j/32*22) for j in range(33) for u in (0,1)];faces=[(2*j,2*j+1,2*j+3,2*j+2) for j in range(32)]
 surface('Roof and back',verts,uvs,faces)
 for side in (-1,1):
  verts=[(3.66*side,0,0)]+[(3.66*side,y,z) for y,z in points]
  uvs=[(0,0)]+[(y*4,z*4) for y,z in points];faces=[(0,j+1,j+2) for j in range(32)]
  surface('Side',verts,uvs,faces)
 scene.render.filepath=str(output/(shape+'.png'));bpy.ops.render.render(write_still=True);print('NET_SHAPE_RENDERED',shape,flush=True)
 for obj in objects:mesh=obj.data;bpy.data.objects.remove(obj,do_unlink=True);bpy.data.meshes.remove(mesh)
