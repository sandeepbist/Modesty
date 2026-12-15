hl.config({
    animations = {
        enabled = true,
    },
})

-- A short rebound for new surfaces. Keep tiled edges and opacity monotonic.
hl.curve("arrive", { type = "bezier", points = { { 0.18, 0.84 }, { 0.24, 1.12 } } })
hl.curve("emphasizedAccel", { type = "bezier", points = { { 0.3, 0 }, { 0.8, 0.15 } } })
hl.curve("standard", { type = "bezier", points = { { 0.2, 0 }, { 0, 1 } } })
hl.curve("settle", { type = "bezier", points = { { 0.18, 0.76 }, { 0.22, 1 } } })
hl.curve("glide", { type = "bezier", points = { { 0.28, 0.06 }, { 0.16, 1 } } })

hl.animation({ leaf = "layersIn", enabled = true, speed = 3.2, bezier = "settle", style = "slide" })
hl.animation({ leaf = "layersOut", enabled = true, speed = 4, bezier = "emphasizedAccel", style = "slide" })
hl.animation({ leaf = "fadeLayers", enabled = true, speed = 1.8, bezier = "settle" })
hl.animation({ leaf = "fadeLayersOut", enabled = true, speed = 5, bezier = "standard" })

hl.animation({ leaf = "windowsIn", enabled = true, speed = 3.6, bezier = "arrive", style = "popin 92%" })
hl.animation({ leaf = "windowsOut", enabled = true, speed = 3, bezier = "emphasizedAccel" })
hl.animation({ leaf = "windowsMove", enabled = true, speed = 3.5, bezier = "settle" })
-- Match the full-width travel and release curve of the four-finger swipe.
hl.animation({ leaf = "workspaces", enabled = true, speed = 5, bezier = "standard", style = "slide" })
hl.animation({ leaf = "specialWorkspace", enabled = true, speed = 3.4, bezier = "settle", style = "slidefadevert 15%" })

hl.animation({ leaf = "fade", enabled = true, speed = 2.2, bezier = "settle" })
hl.animation({ leaf = "fadeOut", enabled = true, speed = 6, bezier = "standard" })
hl.animation({ leaf = "fadePopupsOut", enabled = true, speed = 6, bezier = "standard" })
hl.animation({ leaf = "fadeDim", enabled = true, speed = 2.4, bezier = "glide" })
hl.animation({ leaf = "border", enabled = true, speed = 2.4, bezier = "settle" })
