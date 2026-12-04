extends CharacterBody3D
## The market's player: walks forward at 3 m/s while W is held, falls under gravity.


func _physics_process(delta: float) -> void:
	var ahead := -global_basis.z
	ahead.y = 0.0
	var speed := 3.0 if Input.is_key_pressed(KEY_W) else 0.0
	velocity.x = ahead.normalized().x * speed
	velocity.z = ahead.normalized().z * speed
	velocity.y -= 9.8 * delta
	move_and_slide()
