extends Node3D
## The market square, for the scene composition measures (frame, sight, shapes, coverage, silhouette): a road, a gate,
## a watchtower, stalls, crates, street lamps, a closed tavern with a hearth inside, a fountain and a player with a
## camera at eye height who walks forward on W. Its layout comes from the command line, `-layout <name>`:
## `reference` (the layout every check passes), `second` (the same composition built otherwise: stalls on the far
## side, other lamp spacing, the tower elsewhere in the gate's view, crates elsewhere), and one fake a check must fail:
## `out_of_shot` (the tower behind the gate), `walled` (a wall between the gate and the tower), `stall_on_road`,
## `crates_sunk` (two crates sunk into each other), `lamps_bunched` (the lamps bunched at one end), `dark` (the lamps
## off), `cut` (the tower so near the gate that the frame cuts it).

const ROAD_HALF := 2.0  ## m: the road is 40 long and 4 wide, along x

var layout := "reference"


func _ready() -> void:
	var args := OS.get_cmdline_user_args()
	var i := args.find("-layout")
	if i >= 0 and i + 1 < args.size():
		layout = args[i + 1]
	print("MARKET layout ", layout)
	var world := WorldEnvironment.new()
	world.environment = Environment.new()
	world.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	world.environment.ambient_light_color = Color(0.1, 0.1, 0.12)
	world.environment.ambient_light_energy = 0.2
	add_child(world)
	_body("Ground", "ground", Vector3(0, -0.5, 0), Vector3(80, 1, 80), Color(0.3, 0.35, 0.25))
	_body("Road", "road", Vector3(0, 0.05, 0), Vector3(40, 0.1, 2 * ROAD_HALF), Color(0.4, 0.35, 0.3))
	_marker("Gate", "gate", Vector3(-19, 0, 0))
	_body("GatePostN", "", Vector3(-19, 2, 3), Vector3(0.6, 4, 0.6), Color(0.5, 0.5, 0.5))
	_body("GatePostS", "", Vector3(-19, 2, -3), Vector3(0.6, 4, 0.6), Color(0.5, 0.5, 0.5))
	var tower := Vector3(10, 6, 8)
	if layout == "second":
		tower = Vector3(14, 6, -6)
	elif layout == "out_of_shot":
		tower = Vector3(-30, 6, 0)
	elif layout == "cut":
		tower = Vector3(-15, 6, 0.5)
	_body("Watchtower", "watchtower", tower, Vector3(3, 12, 3), Color(0.55, 0.45, 0.35))
	if layout == "walled":
		_body("Wall", "", Vector3(-6, 5, 3), Vector3(1, 10, 14), Color(0.6, 0.6, 0.6))
	# stalls: 1 m clear of the road's edge
	var side := -1.0 if layout == "second" else 1.0
	var stall_z := side * (ROAD_HALF + 1.0 + 0.75)
	for x: float in [-10.0, -4.0, 2.0, 8.0] if layout != "second" else [-12.0, -7.0, -2.0, 3.0]:
		var z := stall_z
		if layout == "stall_on_road" and x == 2.0:
			z = 0.5
		_body("Stall", "stall", Vector3(x, 1, z), Vector3(2, 2, 1.5), Color(0.7, 0.3, 0.2))
	# crates: apart, or two sunk 0.3 m into each other
	var crates := [Vector3(-14, 0.3, 6), Vector3(-12.5, 0.3, 6), Vector3(4, 0.3, -5), Vector3(5.5, 0.3, -5)]
	if layout == "second":
		crates = [Vector3(12, 0.3, 4), Vector3(14, 0.3, 4), Vector3(-8, 0.3, 6)]
	elif layout == "crates_sunk":
		crates[1] = Vector3(-13.7, 0.3, 6)
	for at: Vector3 in crates:
		_body("Crate", "prop", at, Vector3(0.6, 0.6, 0.6), Color(0.6, 0.45, 0.2))
	# street lamps along the far side of the road
	var lamps := [-16.0, -8.0, 0.0, 8.0, 16.0]
	if layout == "second":
		lamps = [-15.0, -9.0, -3.0, 3.0, 9.0, 15.0]
	elif layout == "lamps_bunched":
		lamps = [-16.0, -14.5, -13.0, -11.5, 16.0]
	for x: float in lamps:
		_lamp(Vector3(x, 0, -side * (ROAD_HALF + 0.5)), layout != "dark")
	# the tavern: a closed room with a hearth inside
	var room := Vector3(-6, 0, -14)
	_body("TavernFloor", "", room + Vector3(0, 0.05, 0), Vector3(6, 0.1, 6), Color(0.4, 0.3, 0.2))
	_body("TavernN", "", room + Vector3(0, 1.75, 3), Vector3(6, 3.5, 0.3), Color(0.5, 0.4, 0.3))
	_body("TavernS", "", room + Vector3(0, 1.75, -3), Vector3(6, 3.5, 0.3), Color(0.5, 0.4, 0.3))
	_body("TavernE", "", room + Vector3(3, 1.75, 0), Vector3(0.3, 3.5, 6), Color(0.5, 0.4, 0.3))
	_body("TavernW", "", room + Vector3(-3, 1.75, 0), Vector3(0.3, 3.5, 6), Color(0.5, 0.4, 0.3))
	_body("TavernRoof", "", room + Vector3(0, 3.6, 0), Vector3(6.4, 0.2, 6.4), Color(0.4, 0.2, 0.2))
	_marker("Hearth", "tavern_hearth", room + Vector3(-1.5, 0, 0))
	_marker("Fountain", "fountain", Vector3(0, 0, 8))
	_player(Vector3(-19, 1, 0))


func _body(name: String, group: String, at: Vector3, size: Vector3, colour: Color) -> StaticBody3D:
	var body := StaticBody3D.new()
	body.name = name
	body.position = at
	if group != "":
		body.add_to_group(group)
	var shape := CollisionShape3D.new()
	var box := BoxShape3D.new()
	box.size = size
	shape.shape = box
	body.add_child(shape)
	var mesh := MeshInstance3D.new()
	var cube := BoxMesh.new()
	cube.size = size
	var paint := StandardMaterial3D.new()
	paint.albedo_color = colour
	cube.material = paint
	mesh.mesh = cube
	body.add_child(mesh)
	add_child(body)
	return body


func _marker(name: String, group: String, at: Vector3) -> void:
	var n := Node3D.new()
	n.name = name
	n.position = at
	n.add_to_group(group)
	add_child(n)


func _lamp(at: Vector3, on: bool) -> void:
	var lamp := _body("Lamp", "street_lamp", at + Vector3(0, 1.5, 0), Vector3(0.2, 3, 0.2), Color(0.2, 0.2, 0.2))
	var light := OmniLight3D.new()
	light.position = Vector3(0, 1.6, 0)
	light.omni_range = 9.0
	light.light_energy = 2.0
	light.visible = on
	lamp.add_child(light)


func _player(at: Vector3) -> void:
	var player := CharacterBody3D.new()
	player.name = "Player"
	player.position = at
	player.add_to_group("player")
	var shape := CollisionShape3D.new()
	var capsule := CapsuleShape3D.new()
	capsule.radius = 0.3
	capsule.height = 1.8
	shape.shape = capsule
	player.add_child(shape)
	var camera := Camera3D.new()
	camera.position = Vector3(0, 0.7, 0)
	camera.current = true
	player.add_child(camera)
	player.set_script(load("res://game/market_walker.gd"))
	add_child(player)
