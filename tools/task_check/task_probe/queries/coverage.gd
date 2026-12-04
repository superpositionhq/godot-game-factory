extends "../query.gd"
## coverage: the light over an area (Lab game grader 1.52.0; contract section 3, "coverage"): at each point of a
## `grid` x `grid` lattice over `box` [x0, z0, x1, z1] at height `height` (y; corners and edges included), the light
## scene_kit.light_at reckons there. "value": {"lux": [...]} (row by row); null without a box.

const Kit := preload("../scene_kit.gd")

var _box: Array = []
var _grid := 6
var _height := 0.0


func load_query() -> void:
	_box = Find.numbers(def.get("box"), 4)
	_grid = clampi(int(floor(Find.num(def, "grid", 6.0) + 0.5)), 2, 16)
	_height = Find.num(def, "height")
	if _box.size() != 4:
		probe.error("coverage %s: a coverage query takes box [x0, z0, x1, z1]" % id)


func sample(_t: float, sample: Dictionary) -> void:
	sample["value"] = null
	if _box.size() != 4:
		return
	var state := Kit.space(probe)
	if state == null:
		probe.error("coverage %s: the physics space can't be read from the game's thread: shadows aren't traced" % id)
	var lux: Array = []
	for i in _grid:
		for j in _grid:
			var x: float = _box[0] + (_box[2] - _box[0]) * j / (_grid - 1)
			var z: float = _box[1] + (_box[3] - _box[1]) * i / (_grid - 1)
			lux.append(Kit.light_at(probe, state, Vector3(x, _height, z)))
	sample["value"] = {"lux": lux}
