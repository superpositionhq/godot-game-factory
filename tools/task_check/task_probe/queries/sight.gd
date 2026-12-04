extends "../query.gd"
## sight: whether one place can see another (Lab game grader 1.52.0; contract section 3, "sight"): rays from the
## point `from` to the lattice points of the drawn boxes of what `to` selects (27 inside each), and how many a body
## blocks; the nodes `to` selects, the player and an object `from` names are seen through (areas never).
## "value": {"rays", "blocked"}; {"capped": true} past 64 boxes; null when `from` doesn't resolve or nothing `to`
## selects draws.

const Kit := preload("../scene_kit.gd")

var _from: Dictionary = {}
var _to: Dictionary = {}


func load_query() -> void:
	_from = Find.obj(def, "from")
	_to = Find.obj(def, "to")
	if _from.is_empty() or _to.is_empty():
		probe.error("sight %s: a sight query takes `from` (a point) and `to` (a select)" % id)


func sample(_t: float, sample: Dictionary) -> void:
	sample["value"] = null
	if _from.is_empty() or _to.is_empty():
		return
	var at: Variant = Find.point(_from)
	if at == null:
		return
	var targets := Find.objects(_to)
	var boxes: Variant = Kit.boxes(targets)
	if boxes == null:
		sample["value"] = {"capped": true}
		return
	if (boxes as Array).is_empty():
		return
	var state := Kit.space(probe)
	if state == null:
		probe.error("sight %s: the physics space can't be read from the game's thread: no sight is read" % id)
		return
	var through: Array = targets + [probe.player()]
	var source := Find.obj(_from, "object")
	if not source.is_empty():
		through.append(Find.first(source))
	var skip := Kit.owned_rids(through)
	var aimed := Kit.thinned(Kit.lattice(boxes))
	var hidden := 0
	for p in aimed:
		if Kit.blocked(state, at, p, skip):
			hidden += 1
	sample["value"] = {"rays": float(aimed.size()), "blocked": float(hidden)}
