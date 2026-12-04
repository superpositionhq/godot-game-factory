extends "../query.gd"
## track (Lab game grader 1.52.0): the objects a select matches (the first 16, found at the first frame of the play's
## clock that any matches), followed every frame of the clock: where each is, its velocity, how many bodies its
## collision shapes touch and whether the play is acting on the game. Each sample lists the frames since the one before.
## rows: {"name", "frames": [[t, x, y, z, vx, vy, vz, contacts, input], ...]}; "gravity": the project's (m/s^2)

const MAX_BODIES := 16  # checks.TRACK_BODIES
const MARGIN := 0.01  # m: what is this near a body's shape touches it

var _select: Dictionary = {}
var _found := false
var _bodies: Array = []  # [weakref, name, last place or null]
var _frames: Array = []  # each body's frames since the previous sample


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
		_frames[i].append([t, at.x, at.y, at.z, velocity.x, velocity.y, velocity.z, _contacts(n), 1 if acting else 0,
			angular.x, angular.y, angular.z, mass])


func _contacts(n: Node3D) -> int:
	## the other bodies within MARGIN of a body's collision shapes, each once
	if not n is CollisionObject3D:
		return 0
	var body := n as CollisionObject3D
	var space := body.get_world_3d().direct_space_state if body.get_world_3d() != null else null
	if space == null:
		return 0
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
	return seen.size()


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
