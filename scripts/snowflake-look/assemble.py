"""Marina's snowflake-jumper look, built from her VRoid export.

  python3 scripts/snowflake-look/assemble.py path/to/mariapp.vrm

Swaps in the textures from tex/ (navy snowflake jumper, black turtleneck,
snowflake necklace, lip gloss, orange/blue eyes, strand-textured hair), turns on
hair shading and outlines, copies her hair clips over from the current
app/models/model.vrm, and writes the result back to app/models/model.vrm.
"""
import json, os, struct, sys
D = os.path.dirname(os.path.abspath(__file__))
MODEL = os.path.join(D, "..", "..", "app", "models", "model.vrm")

def load(path):
    b = open(path, "rb").read(); L = struct.unpack("<I", b[12:16])[0]
    j = json.loads(b[20:20 + L]); bl = struct.unpack("<I", b[20 + L:24 + L])[0]
    return j, b[28 + L:28 + L + bl]

def view(j, bin_, i):
    bv = j["bufferViews"][i]; o = bv.get("byteOffset", 0)
    return bin_[o:o + bv["byteLength"]]

def save(path, j, views):
    out = bytearray()
    for bv, data in zip(j["bufferViews"], views):
        while len(out) % 4: out += b"\0"
        bv["buffer"] = 0; bv["byteOffset"] = len(out); bv["byteLength"] = len(data); out += data
    while len(out) % 4: out += b"\0"
    j["buffers"] = [{"byteLength": len(out)}]
    js = json.dumps(j, separators=(",", ":")).encode()
    while len(js) % 4: js += b" "
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"glTF", 2, 28 + len(js) + len(out)))
        f.write(struct.pack("<I4s", len(js), b"JSON")); f.write(js)
        f.write(struct.pack("<I4s", len(out), b"BIN\0")); f.write(out)

j, b = load(sys.argv[1])
views = [view(j, b, i) for i in range(len(j["bufferViews"]))]

def mat(part):
    return next(m for m in j["materials"] if part in m["name"])

def swap(part, png):
    src = j["textures"][mat(part)["pbrMetallicRoughness"]["baseColorTexture"]["index"]]["source"]
    views[j["images"][src]["bufferView"]] = open(os.path.join(D, "tex", png), "rb").read()

for part, png in (("Tops_01_CLOTH", "jumper.png"), ("Onepiece_00_CLOTH_02", "turtleneck_top.png"),
                  ("Onepiece_00_CLOTH_01", "necklace.png"), ("Body_00_SKIN", "body.png"),
                  ("Face_00_SKIN", "face.png"), ("EyeIris", "iris.png"),
                  ("HAIR_02", "hair_02.png"), ("HAIR_03", "hair_03.png")):
    swap(part, png)

# hair: soft lavender shading, thin dark outline (the export ships it flat-lit)
for part in ("HairBack", "HAIR_02", "HAIR_03"):
    e = mat(part)["extensions"]["VRMC_materials_mtoon"]
    e["shadeColorFactor"] = [0.40, 0.35, 0.55] if part == "HairBack" else [0.50, 0.44, 0.66]
    e["shadingToonyFactor"] = 0.9; e["shadingShiftFactor"] = -0.08
    e["outlineWidthMode"] = "worldCoordinates"; e["outlineWidthFactor"] = 0.0006
    e["outlineColorFactor"] = [0.06, 0.045, 0.10]; e["outlineLightingMixFactor"] = 0.5
    e["parametricRimColorFactor"] = [0.10, 0.09, 0.15]
    e["parametricRimFresnelPowerFactor"] = 5.0; e["parametricRimLiftFactor"] = 0.0

# hair clips: copy the Acc_HairClips mesh (unskinned, parented to the head bone)
cj, cb = load(MODEL)
node = next(n for n in cj["nodes"] if n["name"] == "Acc_HairClips")
cm = cj["meshes"][node["mesh"]]

def copy_view(i):
    views.append(view(cj, cb, i)); bv = dict(cj["bufferViews"][i]); j["bufferViews"].append(bv)
    return len(j["bufferViews"]) - 1

def copy_accessor(i):
    a = dict(cj["accessors"][i]); a["bufferView"] = copy_view(a["bufferView"])
    j["accessors"].append(a); return len(j["accessors"]) - 1

tex_map = {}
def copy_texture(i):
    t = cj["textures"][i]; name = t.get("name")
    for k, tt in enumerate(j["textures"]):   # shared defaults (matcap, black, normal) already exist
        if tt.get("name") == name: return k
    if i not in tex_map:
        img = dict(cj["images"][t["source"]]); img["bufferView"] = copy_view(img["bufferView"])
        j["images"].append(img)
        j["textures"].append({"sampler": 0, "source": len(j["images"]) - 1, "name": name})
        tex_map[i] = len(j["textures"]) - 1
    return tex_map[i]

def remap(o):
    if isinstance(o, dict):
        return {k: (copy_texture(v) if k == "index" and isinstance(v, int) else remap(v)) for k, v in o.items()}
    if isinstance(o, list): return [remap(v) for v in o]
    return o

mat_map = {}
prims = []
for p in cm["primitives"]:
    q = dict(p); q["attributes"] = {k: copy_accessor(v) for k, v in p["attributes"].items()}
    if "indices" in p: q["indices"] = copy_accessor(p["indices"])
    if p["material"] not in mat_map:
        j["materials"].append(remap(cj["materials"][p["material"]])); mat_map[p["material"]] = len(j["materials"]) - 1
    q["material"] = mat_map[p["material"]]; prims.append(q)
j["meshes"].append({"name": "Accessories", "primitives": prims})
j["nodes"].append({"name": "Acc_HairClips", "mesh": len(j["meshes"]) - 1})
head = next(n for n in j["nodes"] if n["name"] == "J_Bip_C_Head")
head.setdefault("children", []).append(len(j["nodes"]) - 1)

save(MODEL, j, views)
print("wrote", MODEL)
