# Scene composition probe reference (pilot only)

**Pilot only — Researcher tasks.** These seven measures are not available for ordinary task writing yet. The content review does not understand them until WP8 adds calibrated support. Use this material only for Researcher pilot tasks; do not submit or distribute it as a default writing skill. WP8 will remove this restriction and restore the how-to to the default skills after review support is ready.

### 2.24 Scene composition: `frame`, `sight`, `clearance`, `overlap`, `spacing`, `coverage`, `silhouette`

How objects sit together and how the camera frames them, each read as one number (Lab game grader 1.52.0). Framing,
sight and silhouette read what is **drawn** (a node's visual instances); clearance and overlap read **collision** (the
physics bodies' shapes; a node with none at all, its drawn parts' boxes, turned with them); spacing reads places;
coverage reads light. Every one is sampled like any measure (`window`, `at`, `agg`; default `last`) and none takes
`since`. A select that matches more than 64 boxes or objects with shapes (1024 parts for a silhouette) has no value
that sample, never 0. How to write a scene task with them: [scene-composition.md](scene-composition.md).

- **`frame`** `{"probe": "frame", "select": <object select>, "field": F}`: how the game's 3D camera frames what the
  select matches, by the drawn boxes of its visual instances (27 lattice points inside each box). `on_screen`: the
  share of the lattice points in view (0-1). `area`: the share of the frame the boxes' outlines cover. `offset`: how
  far their middle on screen is from the frame's centre (viewport fractions: 0 centred, 0.5 at the middle of an edge).
  `third`: how far it is from the nearest crossing of the thirds lines. `occluded`: the share of the points in view a
  ray from the camera finds hidden by a physics body that is neither the selected nodes' nor the player's. Put the
  camera where the shot is with the play's inputs (`teleport_to` with `face`, `view`) and read it with `at` or a
  window after them. No value without a 3D camera.
- **`sight`** `{"probe": "sight", "from": <point>, "to": <object select>, "field": "clear"}`: the share of rays from
  the point to the lattice points of the target's drawn boxes that no physics body blocks (0-1). The targets, the
  player and an `object` the point names are seen through. Lift the point to eye height with `offset`.
- **`clearance`** `{"probe": "clearance", "select": A, "to": B, "field": "distance", "of": "min"}`: each object A
  selects gives its signed distance (m) to the nearest object B selects (never itself), by their collision shapes; below
  0 it is how deep they sink into each other. `of` combines the A objects (default `min`: the closest one). A box,
  sphere or capsule shape is read exactly; a cylinder, convex or concave shape as its box.
- **`overlap`** `{"probe": "overlap", "select": S, "depth": 0.02, "field": "pairs" | "deepest"}`: of the objects the
  select matches, `pairs` counts the pairs that sink into each other deeper than `depth` m (default 0.02); `deepest`
  is how deep the deepest pair sinks (m, 0 when none touch). A node under another matched node is part of it.
- **`spacing`** `{"probe": "spacing", "select": S, "field": F}` by the objects' places: `nn_min`, `nn_max`,
  `nn_mean` (m, each one's distance to its nearest neighbour); `nn_spread` (the spread of those distances over their
  mean: 0 evenly spaced, whatever the spacing); `span` (m, the two furthest apart); `mirror` with `"plane": {"axis":
  "x", "at": 0}` (m, the worst distance from one's mirror image to the nearest one: 0 symmetric); `inside` with
  `"box": [x0, z0, x1, z1]` (how many stand in it). Needs two objects (one for mirror and inside); no value when more
  match than the rows hold (200).
- **`coverage`** `{"probe": "coverage", "box": [x0, z0, x1, z1], "height": y, "grid": 6, "field": F}`: the light at
  each point of a `grid` x `grid` lattice over the box at that height (corners and edges included): each shown
  light's energy times its colour's luminance and Godot's distance and cone attenuation, stopped by a body when it
  casts shadows, plus a colour ambient. `share` with `"above": L` (the share of points at L or more), `min`, `mean`.
  The values are Godot's light units: read them on the reference in the task check before choosing `above`.
- **`silhouette`** `{"probe": "silhouette", "select": S, "field": F}`: the select drawn alone from the game camera,
  in a view twice as wide and high as the camera's. `drawn` (1 when any of it is), `area` (the share of the frame it
  covers), `inside` (the share of it inside the frame: 1 when nothing is cut off), `aspect` (its outline's width over
  its height on screen). It draws, so a play that reads `render` takes none. No value headless.

```json
{"name": "tower_framed_from_gate", "kind": "probe", "required": true, "weight": 2, "needs": ["boots_clean"],
 "describe": "Standing at the gate and facing the watchtower, the whole tower is in the frame.",
 "play": {"name": "gate_view", "seconds": 8, "every": 0.1,
          "inputs": [{"t": 0.5, "teleport_to": {"tag": "gate"}, "distance": 1.5, "face": {"object": {"tag": "watchtower"}}}]},
 "measure": {"probe": "frame", "select": {"tag": "watchtower"}, "field": "on_screen", "window": [1, 8], "agg": "min"},
 "expect": {"op": ">=", "value": 0.9}}
```

