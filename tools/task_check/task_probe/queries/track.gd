extends "../query.gd"
## track (Lab game grader 1.52.0): the objects a select matches (the first 16, found at the first frame of the play's
## clock that any matches), followed every frame of the clock: where each is, its velocity, how many bodies its
## collision shapes touch and whether the play is acting on the game. Each sample lists the frames since the one before.
## rows: {"name", "frames": [[t, x, y, z, vx, vy, vz, contacts, input, wx, wy, wz, mass, supported, pushed], ...]};
## "gravity": the project's (m/s^2). supported: it touches collision that isn't one of the bodies followed, or a followed
## body that does (a stack flying together is unsupported); pushed: it touches something that moved this frame.

const MAX_BODIES := 16  # checks.TRACK_BODIES
const MARGIN := 0.01  # m: what is this near a body's shape touches it
const MOVED := 0.001  # m: a touched thing that moved this far since the frame before pushes (pushed)
const MOVING := 0.05  # m/s: a touched body this fast pushes

var _select: Dictionary = {}
var _found := false
var _bodies: Array = []  # [weakref, name, last place or null]
var _frames: Array = []  # each body's frames since the previous sample
var _was: Dictionary = {}  # a touched collider's instance id -> its place at the frame before (pushed)


func load_query() -> void:
	_select = Find.obj(def, "select")
	Find.check(_select, "%s %s" % [kind, id])


func frame(dt: float) -> void:
	if not probe._counted:
		return  # a frame of a wait or a scene change: the play's clock stands still
	if not _found:
		for n in Find.objects(_select).slice(0, MAX_BODIES):
			if n is Node3D:
				_bodies.append([weakref(n), "%s#%s" % [n.name, n.get_instance_id()], null])
				_frames.append([])
		_found = not _bodies.is_empty()
	var t: float = probe.elapsed()
	var acting: bool = probe._inputs.acting(t)
	# the collision objects of the bodies followed (a body and the ones under it): collider id -> body index
	var own := {}
	var touched := {}  # body index -> {collider id: true}
	for i in _bodies.size():
		var n: Node3D = _bodies[i][0].get_ref()
		if n == null or not n.is_inside_tree():
			continue
		own[n.get_instance_id()] = i
		for c in n.find_children("*", "CollisionObject3D", true, false):
			own[c.get_instance_id()] = i
	for i in _bodies.size():
		var n: Node3D = _bodies[i][0].get_ref()
		if n != null and n.is_inside_tree():
			touched[i] = _touched(n)
	var supported := {}
	for i in touched:
		for cid in touched[i]:
			if not own.has(cid):
				supported[i] = true
	var grew := true
	while grew:  # held up through followed bodies that are held up
		grew = false
		for i in touched:
			if supported.has(i):
				continue
			for cid in touched[i]:
				if own.has(cid) and own[cid] != i and supported.has(own[cid]):
					supported[i] = true
					grew = true
					break
	var now := {}
	for i in touched:
		for cid in touched[i]:
			var o := instance_from_id(cid)
			if o is Node3D:
				now[cid] = (o as Node3D).global_position
	for i in _bodies.size():
		var n: Node3D = _bodies[i][0].get_ref()
		if n == null or not n.is_inside_tree():
			continue
		var at := n.global_position
		var v: Variant = null
		if n is RigidBody3D:
			v = (n as RigidBody3D).linear_velocity
		elif n is CharacterBody3D:
			v = (n as CharacterBody3D).velocity
		elif _bodies[i][2] != null and dt > 0.0:
			v = (at - (_bodies[i][2] as Vector3)) / dt
		else:
			v = Vector3.ZERO
		_bodies[i][2] = at
		var velocity := v as Vector3
		var angular := (n as RigidBody3D).angular_velocity if n is RigidBody3D else Vector3.ZERO
		var mass: Variant = (n as RigidBody3D).mass if n is RigidBody3D else null
		var pushed := false
		for cid in touched[i]:
			pushed = pushed or _moved(cid, now)
		_frames[i].append([t, at.x, at.y, at.z, velocity.x, velocity.y, velocity.z, touched[i].size(),
			1 if acting else 0, angular.x, angular.y, angular.z, mass, 1 if supported.has(i) else 0, 1 if pushed else 0])
	_was = now


func _moved(cid: int, now: Dictionary) -> bool:
	## whether a touched collider moved this frame: its own velocity, else its place since the frame before
	var o := instance_from_id(cid)
	if o is RigidBody3D and (o as RigidBody3D).linear_velocity.length() > MOVING:
		return true
	if o is CharacterBody3D and (o as CharacterBody3D).velocity.length() > MOVING:
		return true
	if o is StaticBody3D and (o as StaticBody3D).constant_linear_velocity.length() > MOVING:
		return true
	return _was.has(cid) and now.has(cid) and (now[cid] as Vector3).distance_to(_was[cid]) > MOVED


func _touched(n: Node3D) -> Dictionary:
	## {collider instance id: true} of the other bodies within MARGIN of a body's collision shapes
	if not n is CollisionObject3D:
		return {}
	var body := n as CollisionObject3D
	var space := body.get_world_3d().direct_space_state if body.get_world_3d() != null else null
	if space == null:
		return {}
	var seen := {}
	for owner_id in body.get_shape_owners():
		if body.is_shape_owner_disabled(owner_id):
			continue
		var at := body.global_transform * body.shape_owner_get_transform(owner_id)
		for k in body.shape_owner_get_shape_count(owner_id):
			var query := PhysicsShapeQueryParameters3D.new()
			query.shape = body.shape_owner_get_shape(owner_id, k)
			query.transform = at
			query.margin = MARGIN
			query.exclude = [body.get_rid()]
			query.collision_mask = body.collision_mask
			for hit: Dictionary in space.intersect_shape(query, 32):
				seen[hit.get("collider_id", 0)] = true
	return seen


func sample(_t: float, sample: Dictionary) -> void:
	var rows: Array = []
	for i in _bodies.size():
		var n: Object = _bodies[i][0].get_ref()
		if n == null and _frames[i].is_empty():
			continue
		rows.append({"name": _bodies[i][1], "frames": _frames[i]})
		_frames[i] = []
	sample["rows"] = rows
	sample["gravity"] = float(ProjectSettings.get_setting("physics/3d/default_gravity", 9.8))
