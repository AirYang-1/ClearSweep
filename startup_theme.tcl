# Read the app's supported settings schema using data operations only, never eval.
proc cs_settings_dict {raw} {
    set raw [string trim $raw]
    if {[string index $raw 0] ne "\{" || [string index $raw end] ne "\}"} {error "Invalid settings object"}
    set rest [string trim [string range $raw 1 end-1]]
    set result [dict create]
    set pattern {\A\s*"([A-Za-z][A-Za-z0-9]*)"\s*:\s*("(?:[^"\\]|\\.)*"|true|false|null|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?|\{[^{}]*\})\s*(,|$)}
    while {$rest ne ""} {
        if {![regexp $pattern $rest matched key value separator]} {error "Invalid settings value"}
        set rest [string trimleft [string range $rest [string length $matched] end]]
        if {$separator eq "," && $rest eq ""} {error "Trailing comma"}
        if {[string index $value 0] eq "\{"} {
            set value [cs_settings_dict $value]
        } elseif {[string index $value 0] eq "\""} {
            set value [string range $value 1 end-1]
        }
        dict set result $key $value
    }
    return $result
}
proc cs_blend {background foreground fraction} {
    scan $background "#%2x%2x%2x" br bg bb
    scan $foreground "#%2x%2x%2x" fr fg fb
    return [format "#%02x%02x%02x" [expr {int(round($br+($fr-$br)*$fraction))}] [expr {int(round($bg+($fg-$bg)*$fraction))}] [expr {int(round($bb+($fb-$bb)*$fraction))}]]
}
proc cs_background_at {y} {
    return [cs_blend $::cs_background $::cs_accent [expr {0.11*pow(1.0-double($y)/240.0,2)}]]
}
proc cs_apply_theme {path} {
    set settings [dict create]
    if {$path ne ""} {
        catch {
            if {[file size $path] > 65536} {error "Settings too large"}
            set stream [open $path r]
            try {fconfigure $stream -encoding utf-8;set settings [cs_settings_dict [read $stream 65537]]} finally {close $stream}
        }
    }
    set theme smoke
    if {[dict exists $settings themeId] && [dict exists $::cs_themes [dict get $settings themeId]]} {set theme [dict get $settings themeId]}
    lassign [dict get $::cs_themes $theme] ::cs_background ::cs_accent
    if {[dict exists $settings accentColor] && [regexp {\A#[0-9a-fA-F]{6}\Z} [dict get $settings accentColor]]} {set ::cs_accent [dict get $settings accentColor]}
    set ::cs_theme_id $theme
    set ::cs_activity_colors [list $::cs_accent [cs_blend $::cs_background $::cs_accent .65] [cs_blend $::cs_background $::cs_accent .25]]
    .root.canvas delete csBackdrop
    .root.canvas create rectangle 0 0 440 240 -outline {} -fill $::cs_background -tag csBackdrop
    for {set y 1} {$y < 240} {incr y} {.root.canvas create line 1 $y 439 $y -fill [cs_background_at $y] -tag csBackdrop}
    .root.canvas create rectangle 0 0 439 239 -fill {} -outline [cs_blend $::cs_background #FFFFFF .2] -tag csBackdrop
    .root.canvas lower csBackdrop
    .root.canvas delete csLogo
    catch {image delete csLogoImage}
    image create photo csLogoImage -width 60 -height 60
    for {set y 0} {$y < 60} {incr y} {
        set pixels [list];set background [cs_background_at [expr {$y+31}]]
        set foreground [cs_blend $::cs_accent #FFFFFF [expr {.25*(1.0-$y/60.0)}]]
        for {set x 0} {$x < 60} {incr x} {lappend pixels [cs_blend $background $foreground [expr {[lindex $::cs_logo_alpha [expr {$y*60+$x}]]/255.0}]]}
        csLogoImage put [list $pixels] -to 0 $y
    }
    .root.canvas create image 30 31 -anchor nw -image csLogoImage -tag csLogo
    if {$::tcl_platform(platform) eq "windows"} {catch {wm iconphoto . -default csLogoImage}}
}
set csSettingsPath ""
if {[info exists env(CLEARSWEEP_APPEARANCE_FILE)]} {
    set csSettingsPath $env(CLEARSWEEP_APPEARANCE_FILE)
} elseif {[info exists env(LOCALAPPDATA)]} {
    set csSettingsPath [file join $env(LOCALAPPDATA) ClearSweep appearance.json]
}
cs_apply_theme $csSettingsPath
