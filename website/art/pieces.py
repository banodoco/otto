"""Bake the three generations of Otto's cast into registered transparent atlases.
blender -b -t 2 -P art/pieces.py -- 2 3 4
"""
import bpy as b, math, sys, json, random
from pathlib import Path
from mathutils import Vector
from math import radians as rad
root=Path(__file__).resolve().parents[1]
pieces=json.loads((root/'src/pieces.json').read_text())
b.ops.wm.read_factory_settings(use_empty=True)
S=b.context.scene
S.render.engine='CYCLES'
S.cycles.samples=15
S.cycles.max_bounces=3
S.cycles.use_denoising=False
S.render.resolution_percentage=100
S.render.film_transparent=True
S.render.image_settings.file_format='WEBP'
S.render.image_settings.color_mode='RGBA'
S.render.image_settings.quality=95
S.render.resolution_x=1728
S.render.resolution_y=920
S.view_settings.view_transform='AgX'
S.view_settings.look='AgX - Medium High Contrast'
S.world=b.data.worlds.new("Sky")
S.world.color=(.43,.46,.66)
cam=b.data.cameras.new("Orthographic")
cam.type='ORTHO'
cam.ortho_scale=12
camera=b.data.objects.new("Camera",cam)
S.collection.objects.link(camera)
camera.location=(0,-24,0)
camera.rotation_euler=(rad(90),0,0)
S.camera=camera

def light(pos,rgb,power,size):
    data=b.data.lights.new('Softbox','AREA')
    data.energy=power
    data.shape='DISK'
    data.size=size
    data.color=rgb
    ob=b.data.objects.new('Softbox',data)
    S.collection.objects.link(ob)
    ob.location=pos
    ob.rotation_euler=(-ob.location).to_track_quat('-Z','Y').to_euler()
light((-6,-6,9),(1,.95,.9),1600,5)
light((7,-3,3),(.48,.72,1),700,4)
light((2,6,6),(.6,.9,1),2000,4)
light((0,2,-7),(.7,.39,1),550,4)
def mat(c,m=0,r=.32,emit=0):
    a=b.data.materials.new('finish')
    a.use_nodes=True
    p=a.node_tree.nodes.get('Principled BSDF')
    p.inputs['Base Color'].default_value=(*c,1)
    p.inputs['Roughness'].default_value=r
    p.inputs['Metallic'].default_value=m
    if emit:
        p.inputs['Emission Color'].default_value=(*c,1)
        p.inputs['Emission Strength'].default_value=emit
    return a
def rgb(h):
    return [(v/255.)**2.4 for v in bytes.fromhex(h[1:])]
cache={}
def box(x,y,z,w,d,h,material,bevel=0,steps=2):
    k=(w,d,h,material,bevel,steps)
    if k not in cache:
        b.ops.mesh.primitive_cube_add(size=1)
        ob=b.context.object
        ob.dimensions=(w,d,h)
        b.ops.object.transform_apply(location=False,rotation=False,scale=True)
        if bevel:
            mod=ob.modifiers.new('Fillet','BEVEL')
            mod.width=bevel
            mod.segments=steps
            mod.harden_normals=True
            b.ops.object.modifier_apply(modifier=mod.name)
            normal=ob.modifiers.new("Normal","WEIGHTED_NORMAL")
            normal.keep_sharp=True
            b.ops.object.modifier_apply(modifier=normal.name)
        ob.data.materials.append(material)
        cache[k]=ob.data
    else:
        ob=b.data.objects.new("Block",cache[k])
        S.collection.objects.link(ob)
    ob.parent=group
    ob.location=(x,y,z)
def tint(c,mix=0):
    return [v*(1-mix)+mix for v in c]
black=mat((.002,.004,.014),.2,.22)
steel=mat((.055,.084,.144),.73,.26)
alum=mat((.49,.55,.72),.74,.27)
mid=mat((.018,.027,.059),.64,.26)
glass=mat((.008,.014,.04),.27,.14)
pane=mat((.028,.051,.095),.61,.14)
warm=mat((1,.52,.17),0,.38,4)
ice=mat((.71,.89,1),0,.28,4)
ruby=mat((1,.023,.02),0,.2,6)
for level in map(int,sys.argv[sys.argv.index('--')+1:]):
    random.seed(95)
    groups=[]
    for i,piece in enumerate(pieces):
        group=b.data.objects.new('Agent',None)
        S.collection.objects.link(group)
        groups.append(group)
        group.location=(i%3*4-4,0,(1-i//3*2)*920/1728*3)
        sign=[-1,1,-1,1,1,-1][i]
        pitch=rad(20 if level==2 else 16 if level==3 else 14)
        yaw=rad((24 if level==2 else 18 if level==3 else 22)*sign)
        from mathutils import Euler
        group.rotation_euler=Euler((pitch,0,yaw),'ZXY').to_matrix().to_euler()
        c=rgb(piece['color'])
        c=[x**1.25 for x in c]
        body=mat(c,.10 if level==2 else .28,.33,.13)
        bright=mat(tint(c,.03),.35,.24,.31)
        edge=mat(c,.55,.18,.04)
        neon=mat(c,0,.26,3)
        glow=mat(tint(c,.38),0,.24,5)
        cells=piece['cells']
        width=1+max(x for x,y in cells)
        fx=piece['eye'][0]-width*.5
        fz=1-piece['eye'][1]
        for j,k in cells:
            x=j+.5-width*.5
            z=.5-k
            if level==2:
                box(x,0,z,.998,.9,.998,body,.072,1)
                continue
            if level==3:
                box(x,0,z,.978,.96,.978,edge,.116,5)
                box(x,-.069,z,.976,.688,.976,bright,.09,4)
                box(x,-.43,z,.91,.139,.91,body,.069,4)
                box(x,-.495,z,.79,.026,.79,bright,.012)
                for side in (-1,1):
                    box(x+.47*side,-.01,z,.06,.6,.62,steel,.025)
                    box(x+.502*side,-.01,z,.012,.39,.39,mid,.005)
                    for dz in range(3):
                        box(x+.514*side,-.01,z+dz*.092-.092,.016,.28,.036,neon,.007)
                    box(x,-.51,z+.33*side,.5,.018,.024,edge,.006)
                for tx in (-.316,.316):
                    box(x+tx,-.51,z-.328,.044,.018,.044,alum,.006)
                box(x,-.503,z+.33,.243,.03,.025,glow,.01)
                box(x,-.03,z+.47,.61,.49,.068,edge,.032)
                for ii in range(4):box(x-.15+.1*ii,-.03,z+.505,.058,.32,.015,mid)
            else:
                # The exact same cell now houses seven lit storeys.
                box(x,0,z,.982,1,.98,mid,.035)
                box(x,0,z,.998,1.02,.715,pane,.012)
                for dz in [-.415,.415]:
                    box(x,0,z+dz,1,1.036,.14,body,.02)
                    box(x,0,z+dz-.02,1.022,1.052,.023,neon,.006)
                for row in range(7):
                    y=z-.3+row*.1
                    box(x,0,y-.045,1.01,1.03,.026,steel)
                    for col in range(9):
                        a=x+col*.105-.42
                        m=random.choices([pane,glass,bright,warm,neon,ice],[25,32,8,7,9,5])[0]
                        box(a,-.516,y,.073,.018,.057,m)
                        if col%3==0: box(a-.05,-.523,y,.014,.018,.097,body)
                        if [j-sign,k] not in cells:
                            box(x-sign*.507,col*.105-.42,y,.016,.067,.052,m)
                for side in [-1,1]:
                    box(x+.46*side,-.53,z,.055,.05,.97,body,.01)
                    box(x+.46*side,-.557,z,.015,.007,.57,neon)
                if [j,k-1] not in cells:
                    for m in range(4):
                        xx=x+(m%2-.5)*.4
                        yy=(m//2-.5)*.4
                        h=random.uniform(.07,.24)
                        box(xx,yy,z+.48+h/2,.345,.33,h,steel,.014)
                        box(xx,yy,z+.48+h,.31,.294,.022,bright)
                    if j==0 or j==width-1:
                        h=.33+random.random()*.14
                        box(x,.09,z+.5+h/2,.022,.021,h,alum)
                        box(x,.09,z+.5+h,.032,.033,.031,ruby)
        if level==2:
            box(fx,-.449,fz,.84,.025,.66,body,.012)
            for s in [-1,1]:
                box(fx+s*.186,-.476,fz,.139,.058,.34,black,.026,2)
        else:
            box(fx,-.513,fz,1.08,.18,.716,edge,.083,5)
            box(fx,-.584,fz,1.002,.116,.651,alum,.056,4)
            box(fx,-.621,fz,.967,.102,.626,black,.05,5)
            box(fx,-.658,fz,.859,.067,.528,glass,.032,5)
            for s in [-1,1]:
                box(fx+s*.18,-.692,fz,.124,.025,.277,neon,.012,4)
                box(fx+s*.18,-.707,fz,.089,.009,.246,glow,.004)
    S.render.filepath=str(root/f'public/art/pieces{level}.webp')
    b.ops.render.render(write_still=True)
    for group in groups:
        for obj in group.children:
            b.data.objects.remove(obj,do_unlink=True)
        b.data.objects.remove(group,do_unlink=True)
