"""Rebuild the two middle landscapes with Blender 4.3.

blender --background --factory-startup --threads 2 --python art/worlds.py
Add -- --preview /some/directory for a quick smaller render, or -- --only outpost.
No textures or extra packages are needed.
"""

import argparse
import math
import random
import sys
from array import array
from pathlib import Path

import bpy
from mathutils import Vector, noise

args = argparse.ArgumentParser()
args.add_argument("--preview", type=Path)
args.add_argument("--only", choices=["valley", "outpost"])
options = args.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
destination = options.preview or Path(__file__).resolve().parents[1] / "public" / "art"
destination.mkdir(parents=True, exist_ok=True)

# Perspective projection. Both worlds share the same camera and river.
HORIZON = 0.728
EYE = 9
SUN = 0.602


def point(u, v, depth):
    return ((u - 0.5) * 1.5 * depth, depth, EYE + (HORIZON - v) * 0.9375 * depth)


def color(code):
    return tuple(bytes.fromhex(code))


def mix(a, b, t):
    t = min(1, max(0, t))
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def tint(c, gain):
    return tuple(k * gain for k in c)


def ramp(v, keys):
    if v < keys[0][0]:
        return keys[0][1]
    for (a, c), (b, d) in zip(keys, keys[1:]):
        if v < b:
            return mix(c, d, (v - a) / (b - a))
    return keys[-1][1]


def linear(value):
    return value / 3294.6 if value < 10.315 else ((value + 14.025) / 269.025) ** 2.4


# Batch the scenery as a single mesh with per-face and per-vertex colours.
vertices = []
faces = []
colors = array("f")


def face(c, *p, gradient=None):
    n = len(vertices)
    vertices.extend(p)
    faces.append(tuple(range(n, n + len(p))))
    if gradient is None:
        colors.extend((*map(linear, c), 1) * len(p))
    else:
        for col in gradient:
            colors.extend((*map(linear, col), 1))


def patch(u, v, w, h, c, d):
    face(c, point(u, v, d), point(u+w, v, d), point(u+w, v+h, d), point(u, v+h, d))


def sky(city):
    rng = random.Random(168)
    keys = [(0, color("07081a")), (.31, color("10102c")),
            (.48, color("1d1846")), (.55, color("2b215d")),
            (.63, color("533187")), (.69, color("894290")), (.8, color("fb7990"))]
    glow = [(.40, color("1d1849")), (.51, color("38236c")),
            (.576, color("61359e")), (.646, color("bd55b0")),
            (.69, color("fd8298")), (.717, color("ffb87e")), (.75, color("fff4b1"))]

    def atmosphere(u, v):
        brightness = math.exp(-((u-SUN)/.345)**2) * min(1, max(0, (v-.358)/.235))
        c = mix(ramp(v, keys), ramp(v, glow), brightness)
        if city and v > .18:
            c = mix(c, (16,47,105), .35*math.exp(-((v-.52)/.13)**2))
            c = mix(c, (156,67,113), .37*math.exp(-((v-.67)/.05)**2))
            # Amber and blue city glow reflected under a bank of cirrus.
            c = mix(c, (83,133,220), .43 * math.exp(-((u-.83)/.11)**2-((v-.63)/.14)**2))
            loc = Vector((u*6, v*37+math.cos(u*6)*.66, 3.4))
            density = noise.fractal(loc, .77, 2.04, 5, noise_basis="PERLIN_NEW")
            below = noise.fractal(loc+Vector((0,.15,0)), .77, 2.04, 5, noise_basis="PERLIN_NEW")
            amount = min(1,max(0,(density-.095)*3.2))*min(.78,max(0,(v-.245)*2))
            base = mix((15,18,57), (79,40,118), (v-.47)/.212)
            cloud = mix(base, (252,129,126), min(1,max(0,(density-below)*3.8))*max(0,(v-.48)*4.3))
            c = mix(c, cloud, amount)
        return mix(c, (320, 181, 81), 1.01 * math.exp(
            -((u-SUN)/.115)**2 - ((v-.708)/.061)**2))

    n = 320 if city else 72
    # Reuse corner samples across the sky mesh.
    prev = None
    intervals = [j/n for j in range(-1, n+1)]
    if city:
        intervals = [j/n for j in range(-1, n+1) if j%5 == 0 or .2 <= j/n <= .76 or j == -1]
    for i in range(-1, n+2):
        row = [(point(i/n,v,2500), atmosphere(i/n,v)) for v in intervals]
        if prev is not None:
            for j in range(len(row)-1):
                tile = [prev[j], row[j], row[j+1], prev[j+1]]
                face(None, *(p for p, _ in tile), gradient=[c for _, c in tile])
        prev = row

    for _ in range(740 if city else 490):
        u, v = rng.random(), rng.uniform(0, .66)
        r = rng.random()**5
        col = mix(atmosphere(u, v), rng.choice([(184, 197, 250), (180, 146, 251), (252, 214, 242)]),
                  (.26+.65*r) * min(1, (.66-v)/.18))
        w = (.00046 + .00065*r) * (0.8 if city else 1)
        patch(u-w/2, v-w*.8, w, w*1.6, col, 2300)
        if r > .9:
            patch(u-w*2.7, v-w*.4, w*5.4, w*.8, tint(col, .71), 2310)
            patch(u-w*.24, v-w*5.6, w*.48, w*11.2, tint(col, .71), 2310)

    # Sun above the pass.
    for i in range(48):
        a, b = [t * math.tau / 48 for t in (i, i+1)]
        face((330, 300, 189), point(SUN, .704, 2180),
             point(SUN+.020*math.cos(a), .704+.0320*math.sin(a), 2180),
             point(SUN+.020*math.cos(b), .704+.0320*math.sin(b), 2180))

    if city:
        return
    # The earlier console renders simple horizontal bands lit from below.
    d = 2090
    clusters = [(.035, .505, .27), (.215, .592, .19), (.398, .592, .134),
                (.538, .642, .12), (.753, .599, .217), (.952, .447, .278),
                (.918, .64, .19), (.406, .682, .14), (.055, .38, .117)]
    for center, base, span in clusters:
        for i in range(8):
            d -= 1
            u = center + rng.uniform(-.52, .26) * span
            v = base + rng.uniform(-.12, .114) * span
            width = span*rng.uniform(.11, .57)
            height = span*rng.uniform(.024, .106)
            fac = min(1, 0.3 + .82*(v-.5)/.15)
            shadow = mix(atmosphere(u, v), (40, 23, 86), .26+.32*fac)
            light = mix(atmosphere(u, v), (253, 119, 161), (.18+.58*fac)*fac)
            coords = [(0, 0), (.11, -.22), (.31, -.32), (.49, -.94), (.7, -.94), (.82, -.33), (.91, -.29), (1, 0)]
            bank = [point(u+x*width, v+y*height, d) for x, y in coords]
            face(shadow, *bank)
            # Pink rays catch the low clouds just above the pass.
            glint = mix(shadow, light, (.18 + .38 * fac) * max(.08,1-abs(u-SUN)))
            if u < SUN:
                face(glint, *[point(u+width*x, v+height*y, d-.28) for x, y in
                               [(.34,0),(.68,-.93),(.8,-.3),(.91,-.28),(1,0)]])
            else:
                face(glint, *[point(u+width*x, v+height*y, d-.28) for x, y in
                               [(0,0),(.11,-.22),(.31,-.32),(.49,-.94),(.58,-.34),(.65,0)]])
            face(light, bank[0], bank[-1], point(u+width*.73, v+height*.145, d),
                 point(u+width*.25, v+height*.21, d))


def mountains(city):
    # Profile heights in image space. Each ridge fans towards the camera into
    # a triangular, irregular slope. Distance and elevation model the haze.
    layers = [
        (1420, [.13,.175,.1,.152,.108,.122,.084,.093,.055,.061,.034,.023,.03,
                .026,.075,.062,.107,.116,.085,.134,.161,.173]),
        (840, [.175,.121,.193,.113,.087,.067,.088,.052,.04,.031,.011,.015,.008,
               .013,.038,.058,.104,.081,.162,.232,.148,.184]),
        (455, [.128,.145,.096,.083,.064,.043,.01,.036,.009,.014,.006,.003,.001,
               .006,.009,.039,.042,.062,.104,.093,.136,.128]),
        (246, [.122,.082,.084,.043,.028,.018,.033,.016,.005,-.004,-.01,-.012,-.015,
               -.016,-.011,.005,.025,.048,.077,.064,.109,.133])
    ]
    shadow = [color(x) for x in ["643e93","37286d","211b52","121236"]]
    light = [color(x) for x in ["bd65ad","7c56aa","422c81","282052"]]
    snow = [color(x) for x in ["ec97cc","e0ade4","9d9ecd","8b8ba6"]]
    for layer, (d, profile) in enumerate(layers):
        rng = random.Random(8200+layer)
        n = len(profile)-1
        resolution = 6 if city else 2
        height = []
        for i in range(resolution*n):
            k = i//resolution
            v = i/resolution-k
            s = (1-v)*profile[k] + v*profile[k+1]
            u = (i/resolution-.5)/20
            if i%resolution != 0:
                u += rng.uniform(-.013,.013)/resolution
                s += rng.uniform(-.01,.012)*(.3+min(1, s/.06))
            height.append((u, s))
        heights = [-.025, .02, .10, .25, .48, .71, .87, 1]
        if city:
            heights = [-.035, .015, .06, .12, .19, .26, .33, .4, .48, .55, .63, .72,
                       .78, .82, .86, .91, .94, .97, 1]
        rows = []
        for j, t in enumerate(heights):
            row = []
            for i, (u, h) in enumerate(height):
                p = (1-t)*min(.2, max(.0, h))
                jitter = rng.uniform(-.06,.06)*p * (.4 if city else 1)
                x = u + jitter + math.cos(i*.85)*.114*p
                z = h*t-(1-t)*.119 + rng.uniform(-.11, .11)*p
                noise_depth = .014*math.cos(i*1.06)+rng.uniform(-.009,.009)
                depth = d*(.71+.29*t + noise_depth*(.49 if city else 1))
                row.append(point(x, HORIZON-z, depth))
            rows.append(row)
        for j in range(len(rows)-1):
            for i in range(len(height)-1):
                a, b = rows[j][i:i+2]
                c, e = rows[j+1][i:i+2]
                for tri in [(a, b, c), (b, e, c)]:
                    a1, b1, c1 = map(Vector, tri)
                    center = (a1+b1+c1)/3
                    normal = (b1-a1).cross(c1-a1).normalized()
                    x = center.x/center.y/1.5+.5
                    h = (center.z-EYE)/center.y/.9375
                    dot = normal.dot(Vector((1 if x<SUN else -1, .21, .29)))
                    lit = min(1, max(0, (dot+.13)*1.12))
                    col = mix(shadow[layer], light[layer], lit)
                    if layer <= 1 and h>rng.uniform(.104,.152):
                        col = mix(col, snow[layer], .12+.86*lit)
                    col = tint(col, rng.uniform(.87, 1.08))
                    rim = math.exp(-((x-SUN)/.19)**2-(max(0,h)/.12)**2)
                    fog = [.79,.61,.475,.315][layer]
                    col = mix(col, (252,129,148), rim*fog)
                    col = mix(col, (148,86,171), .26*max(0,1-h/.079)*fog)
                    if city:
                        col = mix(col, (93,114,169), .26 + .21*fog)
                        col = mix(col, (246,128,165), .43*math.exp(-((x-SUN)/.165)**2-(h/.082)**2))
                    face(col, *tri)


def river(depth):
    # River snakes from the far pass between two wooded banks.
    u = 36/depth
    center = ramp(u, [(0, (.602, 0, 0)), (.216, (.54, 0, 0)), (.4, (.58, 0, 0)),
                      (.56, (.51, 0, 0)), (.8, (.57, 0, 0)), (1, (.445, 0, 0)),
                      (1.3, (.39, 0, 0))])[0]
    return (center-.5)*1.5*depth, 6.7+3.4*u


def shore(depth, side):
    center, width = river(depth)
    return center + side * width


def stream(city):
    rng = random.Random(3232)
    for i in range(48):
        d, end = [30 * 1.051**j for j in (i, i+1)]

        def water(y):
            return mix(color("101945"), color("bf6eb1"), (y-32)/114)
        face(None, (-250,d,0), (250,d,0), (250,end,0), (-250,end,0),
             gradient=(water(d), water(d), water(end), water(end)))
    for i in range(580 if city else 255):
        d = 34 * 4.8**rng.random()
        x = rng.uniform(-1, 1)
        center, width = river(d)
        w = rng.uniform(.07,2.1)*d/60
        h = rng.uniform(.06,.41)*d/60
        c = mix(color("363b83"), color("d78ac4"), (d-33)/99)
        if abs(x-.22) < rng.uniform(.04,.47):
            c = mix(c, (255,175,154), (d-45)/99)
        c = tint(c, rng.uniform(.85,1.35))
        x = center+x*width
        face(c, (x,d,.033), (x+w,d,.033), (x+w*.85,d+h,.033), (x+w*.22,d+h,.033))


def pine(x, y, z, size, c, side, rng, city):
    # Side-light the individual facets.
    n = 6 if city else 4
    w = .022*size
    face(tint(c,.73), (x-w,y,z-size*.08), (x+w,y,z-size*.08),
         (x+w,y,z+size*.22), (x-w,y,z+size*.22))
    for i in range(4 if city else 3):
        t = i/(4 if city else 3)
        base = z+size*(.07+.73*t)
        r = size*(.218-.14*t)
        tip = (x, y, z+size*(.55+.67*t))
        ring = [(x+math.cos(a*math.tau/n)*r, y+math.sin(a*math.tau/n)*r, base) for a in range(n)]
        for k in range(n):
            col = tint(c, 1-.22*side*math.cos((k+.5)*math.tau/n)+.12*t)
            face(col, ring[k-1], ring[k], tip)


def banks(city):
    rng = random.Random(2587)
    for side in (-1, 1):
        def hill(y, delta):
            s = .1 + max(0, delta-1)*(.186 + .099*math.cos(.148*y+side))
            return min(12, s+.073*delta*math.sin(.2*y+.14*delta))

        def soil(y):
            if city:
                return mix(color("05051a"), color("544882"), (y-30)/116)
            return mix(color("070822"), color("43306e"), (y-30)/132)

        rows = []
        for i in range(77):
            y = 14*1.033**i
            row = []
            for delta in [0, .8, 2.5, 6, 9.5, 15, 23, 39, 67, 109, 145]:
                x = shore(y,side) + side*delta
                z = hill(y,delta)
                row.append((x, y, z))
            rows.append(row)
        for i in range(len(rows)-1):
            for j in range(len(rows[0])-1):
                a, b = rows[i][j:j+2]
                c, e = rows[i+1][j:j+2]
                for tri in [(a,b,c),(b,e,c)]:
                    col = tint(soil(a[1]), rng.uniform(.75,1.29))
                    if j == 0:
                        col = tint(col,1.69)
                    face(col, *tri)
        for i in range(1250 if city else 860):
            d = rng.uniform(30,151)
            delta = rng.uniform(1, .85*d)
            if city and side == 1 and 39<d<98 and delta<42:
                continue
            x = shore(d,side)+side*delta
            z = hill(d,delta)-.52
            size = rng.uniform(1.75,5.75)*rng.uniform(.52,1.12)
            if city and side == -1 and d < 50 and x > -16:
                size *= .25
            c = tint(soil(d), rng.uniform(.675,1.18))
            pine(x,d,z,size,c,side,rng,city)
        for d, delta, size in [(39, 13, 9), (33, 18, 13), (48,25,11)]:
            if side == -1:
                delta += 3
            x = shore(d,side)+side*delta
            pine(x,d,hill(d,delta)-1,size,(6,6,24),side,rng,city)


def outpost():
    rng = random.Random(9843)
    cyan = (110, 340, 378)
    sun = (408, 222, 129)
    lilac = (257, 154, 312)
    hot = (469, 59, 126)

    def structure(x, y, z, width, length, height, c, flare=False, taper=1):
        # Front, left and right sides use three twilight values.
        # Tapered and stepped segments break up the skyline.
        def ring(r, top):
            return [(x+dx*r*width*.5, y+dy*r*length*.5, top)
                    for dx, dy in [(-1,-1), (1,-1), (1,1), (-1,1)]]
        bottom = ring(1, z)
        top = ring(taper, z+height)
        face(c if flare else tint(c, 1.53), *top)
        face(c, *bottom)
        for i, t in enumerate([1.62, 1, .84, .75]):
            face(c if flare else tint(c, t), bottom[i-1], bottom[i], top[i], top[i-1])

    def rod(a, b, radius, c):
        start, end = Vector(a), Vector(b)
        s = (end-start).normalized()
        u = s.cross(Vector((0, -1, 0))).normalized()*radius
        v = s.cross(u)
        corners = [u, v, -u, -v]
        for j in range(4):
            i, k = corners[j-1], corners[j]
            face(c, start+i, start+k, end+k, end+i)

    def tower(x, y, height, width, hero=False):
        depth = rng.uniform(.72, 1.13) * width
        haze = min(.7,max(0, (y-47)/120))
        c = tint(mix(color("141735"), color("6b5ba1"), haze), rng.uniform(.82,1.12))
        edge = tint(c, 1.48)
        beacon = rng.choice([lilac, sun, cyan])
        if hero:
            beacon = cyan
        else:
            beacon = tint(beacon, 1.22)
        structure(x,y,-.6, width+.56, depth+.4, height*.28+.6, tint(c,.82))
        structure(x,y,.04, width, depth, height, c)
        structure(x,y,height-.24, width+.2, depth+.18, .27, edge, taper=.94)
        structure(x,y,height, width*.76, depth*.77, rng.uniform(.31, .87), c, taper=.76)
        left = x-width*.5
        front = y-depth*.5
        levels = int((height-1.11)/.49)
        cols = max(3, int(width/.398))
        band = rng.random() < .25
        for floor in range(3,levels+1):
            z = .35+.485*floor
            hot_floor = rng.random() < .08
            if floor%5 == 4:
                structure(x,y,z-.07,width+.08,depth+.08,.087,tint(c,.72))
            if hot_floor and not hero:
                structure(x,y,z,width+.04,depth+.04,.063,tint(beacon, .71), True)
                continue
            for i in range(cols):
                light = rng.choice([sun,sun,lilac,cyan]) if rng.random()<.25 else beacon
                col = tint(light, rng.uniform(.38,.93)) if rng.random()<.36 else tint(c,.63)
                u = left+(i+.5)*width/cols
                v = front+(i+.5)*depth/cols
                w = (.79 if band else .51)*width/cols
                if rng.random()<.78:
                    face(col, (u-w*.5,front-.012,z), (u+w*.5,front-.012,z),
                         (u+w*.5,front-.012,z+.11), (u-w*.5,front-.012,z+.11))
                if rng.random()<.76:
                    face(col, (left-.013,v-w*.5,z), (left-.013,v+w*.5,z),
                         (left-.013,v+w*.5,z+.105), (left-.013,v-w*.5,z+.105))
        if height > 9:
            structure(x,y,height*.815,width+.38,depth+.48,.53,tint(c, .72), taper=1.05)
            structure(x,y,height*.815+.12,width+.44,depth+.53,.071,beacon,True)
            for s in (-1,1):
                u = x+s*(width*.5-.16)
                structure(u,front,height*.2,.36,.33,height*.8,edge)
                structure(u,front-.19,height*.6,.049,.043,height*.395,
                          tint(beacon, .83),True)
        if hero:
            # A blue observation gallery and paired antennae over the outpost.
            structure(x,y,height,width*.64,depth*.62,1.6,c)
            structure(x,y,height+1.5,width*1.12,depth*1.2,.36,edge,taper=1.15)
            structure(x,y,height+1.86,width*1.14,depth*1.18,.44,cyan,True)
            structure(x,y,height+2.3,width*1.37,depth*1.35,.41,c,taper=.77)
            for side in (-1,1):
                u = x+side*.35*width
                structure(u,y,height+2.54,.19,.19,2.1,edge,taper=.27)
                structure(u,y,height+4.62,.126,.126,.139,hot,True)
        elif height>7 and rng.random()<.65:
            h = rng.uniform(.9, 2.71)
            structure(x,y,height,.108,.122,h,edge,taper=.42)
            structure(x,y,height+h,.112,.115,.111,hot,True)

    # The far bank first. Lower warehouses follow the nearer contours.
    for y, start, end in [(112, 17, 86), (99, 18, 83), (91, 13, 69),
                          (84, 16, 73), (71, 16, 53), (55, 17, 46)]:
        for x in range(start, end, 5):
            n = y + rng.uniform(-1.9,1.9)
            limit = 10.6 if y>62 else 6
            tower(x+rng.uniform(-.45,.45), n, rng.uniform(3.1,limit)+.054*x,
                  rng.uniform(2, 4))
    tower(31.3, 63, 14.55, 3.86, hero=True)
    tower(25.6, 65, 12.21, 3.38)
    tower(38.1, 67, 13.88, 3.79)
    tower(19.2, 61, 8.53, 3.26)
    tower(23.7, 77, 12, 3.71)
    tower(44, 71, 12.3, 3.9)
    for i in range(46):
        y = rng.uniform(70, 116)
        x = shore(y,-1)-rng.uniform(1.7,26)
        tower(x, y, rng.uniform(2.2,7.85), rng.uniform(1.42,3.8))

    # Elevated expressway with cable stays and tracks of passing lights.
    bridge = color("191332")
    y = 48
    crossing, width = river(y)
    structure(crossing,y,2.41,59,2.11,.61,bridge)
    structure(crossing,y-1.08,2.84,59,.065,.044,(350, 123, 80),True)
    structure(crossing,y-1.08,2.52,59,.065,.058,(126, 181, 346),True)
    for col in [-1,1]:
        a = crossing+width*col*.764
        structure(a,y,-.24,.75,2.2,3.3,bridge,taper=.68)
        structure(a,y,.11,1.42,2.46,.41,bridge,taper=.88)
        for side in (-1,1):
            start = y+.82*side
            top = y+.51*side
            rod((a,start,3), (a,top,7), .13, color("29204d"))
            structure(a,top,7,.104,.104,.13,hot,True)
            for i in range(1,8):
                rod((a-col*i*.95,start,3.13), (a,top,5.51+i*.17),
                    .024, color("1d1938"))
                if i < 6:
                    rod((a+col*i*.91,start,3.13), (a,top,5.51+i*.17),
                        .024, color("1d1938"))
    for i in range(-10,11):
        x = crossing+i*2.15
        structure(x,y-1,3.014,.045,.045,.55,bridge)
        structure(x,y-1,3.561,.12,.08,.07,sun,True)
        if rng.random()<.7:
            structure(x+rng.uniform(-1.1,.85),y-.66,3.08,rng.uniform(.31,.82),.11,.044,hot,True)
        if rng.random()<.7:
            structure(x+rng.uniform(-1.1,.8),y+.52,3.1,rng.uniform(.21,.76),.08,.039,cyan,True)

    # A sweeping approach to the bridge becomes the expressway in the final city.
    controls = [Vector(v) for v in [
        (-17.9, 22, 1.8), (-5.1, 31, 1.87), (-19.1, 48, 3.015), (-5.9, 48, 3.015)
    ]]

    def approach(t):
        a, b, c, d = controls
        return a*(1-t)**3 + 3*b*(1-t)**2*t + 3*c*(1-t)*t*t + d*t**3

    prev = None
    for i in range(77):
        t = i/76
        p = approach(t)
        along = (approach(t+.005)-approach(t-.005)).normalized()
        normal = Vector((-along.y, along.x, 0)).normalized()
        up = Vector((0,0,1))
        if prev is not None:
            start, offset = prev

            def strip(side, w, h, c):
                face(c, start+offset*(side-w)+up*h, start+offset*(side+w)+up*h,
                     p+normal*(side+w)+up*h, p+normal*(side-w)+up*h)
            strip(0, .976, 0, (25, 30, 66))
            strip(0, .016, .011, (196, 159, 120))
            for side in (-1, 1):
                face(bridge, start+offset*side, p+normal*side,
                     p+normal*side-up*.27, start+offset*side-up*.27)
                strip(.99*side, .046, .016, color("534267"))
                strip(.894*side, .018, .013, (156, 147, 214))
                strip(.477*side, .015, .012, (109, 119, 164))
                for lane in (.25, .66):
                    if rng.random() < .72:
                        light = (410, 69, 82) if side == -1 else (138, 250, 397)
                        trail = tint(light, rng.uniform(.44,1.13))
                        strip((lane-.068)*side, .027, .042, trail)
                        strip((lane+.068)*side, .027, .042, trail)
            if i%7 == 0:
                x,y,z = p+normal*.97
                structure(x,y,z,.044,.044,.48,bridge)
                structure(x,y,z+.48,.09,.07,.07,sun,True)
            if i%12 == 0:
                x,y,z = p
                structure(x,y,-.15,.42,.42,z,bridge,taper=1.27)
        prev = (p, normal)

    # Reflections on the river.
    for _ in range(170):
        y = rng.uniform(34, 49)
        x = rng.choice([crossing-6, crossing+5, crossing+7, crossing+9])+rng.uniform(-1.1,1.1)
        w = rng.uniform(.07, .35)
        c = tint(rng.choice([lilac,cyan,hot,sun]),rng.uniform(.26,.65))
        face(c, (x-w,y,.07), (x+w,y,.07), (x+w,y+.14,.07), (x-w,y+.14,.07))



def render(name):
    city = name == "outpost"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    vertices.clear()
    faces.clear()
    del colors[:]
    sky(city)
    mountains(city)
    stream(city)
    banks(city)
    if city:
        outpost()
    scene = bpy.context.scene
    camera = bpy.data.cameras.new("Mountain pass")
    camera.lens = 24
    camera.sensor_width = 36
    camera.shift_y = (HORIZON-.5)/1.6
    camera.clip_end = 3300
    scene.camera = bpy.data.objects.new("Camera", camera)
    scene.collection.objects.link(scene.camera)
    scene.camera.location = (0, 0, EYE)
    scene.camera.rotation_euler = (math.pi/2, 0, 0)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    attr = mesh.color_attributes.new(name="albedo", type="FLOAT_COLOR", domain="CORNER")
    attr.data.foreach_set("color", colors)
    mat = bpy.data.materials.new("Twilight")
    mat.use_nodes = True
    mat.cycles.emission_sampling = "NONE"
    tree = mat.node_tree
    tree.nodes.clear()
    light = tree.nodes.new("ShaderNodeEmission")
    layer = tree.nodes.new("ShaderNodeVertexColor")
    layer.layer_name = "albedo"
    tree.links.new(layer.outputs["Color"], light.inputs["Color"])
    tree.links.new(light.outputs[0], tree.nodes.new("ShaderNodeOutputMaterial").inputs[0])
    mesh.materials.append(mat)
    scene.collection.objects.link(bpy.data.objects.new(name, mesh))
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 2 if options.preview else 8
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 0
    scene.render.resolution_x = 1920
    scene.render.resolution_y = 1200
    scene.render.resolution_percentage = 60 if options.preview else 100
    scene.view_settings.view_transform = "Standard"
    scene.render.image_settings.file_format = "WEBP"
    scene.render.image_settings.quality = 94
    scene.render.filepath = str(destination / f"{name}.webp")
    if city:
        scene.use_nodes = True
        nodes = scene.node_tree
        nodes.nodes.clear()
        source = nodes.nodes.new("CompositorNodeRLayers")
        glare = nodes.nodes.new("CompositorNodeGlare")
        glare.glare_type = "FOG_GLOW"
        glare.quality = "HIGH"
        glare.threshold = .32
        glare.size = 8
        output = nodes.nodes.new("CompositorNodeComposite")
        nodes.links.new(source.outputs[0], glare.inputs[0])
        bloom = nodes.nodes.new("CompositorNodeGlare")
        bloom.glare_type = "FOG_GLOW"
        bloom.quality = "HIGH"
        bloom.threshold = .78
        bloom.size = 6
        nodes.links.new(glare.outputs[0], bloom.inputs[0])
        nodes.links.new(bloom.outputs[0], output.inputs[0])
    bpy.ops.render.render(write_still=True)


for world in ([options.only] if options.only else ["valley", "outpost"]):
    render(world)
