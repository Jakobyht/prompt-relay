# Cinematic Blender

## core

Choose the camera before modeling. Block the start, extremes and end with boxes. Build only what affects the picture, including shadows, reflections, refraction and contact. Use real dimensions. Construct silhouettes and joints before surface detail. Give wear a cause. Sew garments from cut panels and let gravity settle them. Trace light from the source through the surface into the lens. Change one variable per test.

Never show a face, even in profile, in mirrors, on screens, in a crowd or during a turn. Frame backs, hands or objects. Restage a risky shot. Avoid blank heads and blur as substitutes. Propose cheap test frames and continuous motion checks. The local editor renders and verifies the result.

## camera

Position sets perspective. At a fixed viewpoint changing the focal length crops the view. For horizontal sensor fit and square pixels, frame width equals optical depth times sensor width divided by focal length. At 1 m a 36 mm sensor and 45 mm lens span 800 mm. At 1440 pixels a 1 mm lip spans 1.8 pixels. Budget detail at the closest approach. Keep proxies for offscreen reflections, shadows, bounce, collision and shutter travel.

## props

Separate parts by how they are manufactured. For a turned object, measure radius against height, trace the exterior upward and revolve around local Z. Return along the inside for an open mouth. Merge the axis and seam. With projected radius R and n sides, radial silhouette error is R × (1 − cos(π/n)). Add bevels where highlights need width, pivots at real joints and plausible clearance. Put polish on grips, dust on upward surfaces and oxidation along moisture paths. Check the silhouette and moving glints.

## tailoring

Draft flat panels at the stitch line. Separate ease from seam allowance. Match notch counts and direction. Wrap pieces around smooth collision forms, keeping seam partners on the same side of each obstacle. Store the flat rest_shape_key. Join paired vertices with loose edges without faces. Enable use_sewing_springs with a finite positive sewing_force_max. Leave cuffs, neck and hem open. Ramp gravity after sewing. Measure the worst gap before joining only intended partners. Test self-contact for motion. Project trim onto the subdivided cloth before adding thickness.

## lighting

A glossy surface reflects its surroundings. With outward unit normal N and unit direction V toward the lens, place a strip light along 2(N · V)N − V from the target point. Rotate the strip to shape the reflection. A larger apparent source softens shadow edges. Roughness blurs the reflection. Hold camera, seed and exposure fixed for comparisons. Couple the visible practical and its spill to one event curve. Check transmission bounces and normals before raising samples. Compare raw and denoised crops in motion.

## checks

Evaluate world-space contact points on each frame. Check foot sliding, penetration, arm jumps and flickering glints. For a head marker with local +Y pointing out through the nose, flag any angle below 120 degrees between forward and the direction toward the lens. Inspect the actual frames for reflections, cheeks and shutter travel even after a pass. Drive movement, spill and sound from one timeline. Inspect the instant before, on and after a cue.
