# Read the app's supported settings schema using data operations only, never eval.
proc cs_settings_dict {raw} {
    set rest [string trim $raw]
    set result [cs_settings_object rest 0]
    if {$rest ne ""} {error "Trailing settings content"}
    return $result
}
# A local wallpaper profile adds a second level. Braces inside a quoted filename
# are part of its value. Do not interpret strings as Tcl lists or commands.
proc cs_settings_object {source depth} {
    upvar 1 $source rest
    if {$depth > 2 || [string index $rest 0] ne "\{"} {error "Invalid settings object"}
    set rest [string trimleft [string range $rest 1 end]]
    set result [dict create]
    set scalar {\A(?:"(?:[^"\\]|\\.)*"|true|false|null|-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][-+]?[0-9]+)?)}
    while {[string index $rest 0] ne "\}"} {
        if {![regexp {\A"([A-Za-z][A-Za-z0-9]*)"\s*:\s*} $rest field key]} {error "Invalid settings key"}
        set rest [string range $rest [string length $field] end]
        if {[string index $rest 0] eq "\{"} {
            set value [cs_settings_object rest [expr {$depth + 1}]]
        } else {
            if {![regexp $scalar $rest value]} {error "Invalid settings value"}
            set rest [string trimleft [string range $rest [string length $value] end]]
            if {[string index $value 0] eq "\""} {set value [string range $value 1 end-1]}
        }
        dict set result $key $value
        if {[string index $rest 0] eq "\}"} {break}
        if {[string index $rest 0] ne ","} {error "Missing separator"}
        set rest [string trimleft [string range $rest 1 end]]
        if {[string index $rest 0] eq "\}"} {error "Trailing comma"}
    }
    set rest [string trimleft [string range $rest 1 end]]
    return $result
}
proc cs_blend {background foreground fraction} {
    scan $background "#%2x%2x%2x" br bg bb
    scan $foreground "#%2x%2x%2x" fr fg fb
    return [format "#%02x%02x%02x" [expr {int(round($br+($fr-$br)*$fraction))}] [expr {int(round($bg+($fg-$bg)*$fraction))}] [expr {int(round($bb+($fb-$bb)*$fraction))}]]
}
proc cs_background_at {y} {
    return [cs_blend $::cs_background $::cs_accent [expr {0.157*$::cs_glow*pow(1.0-double($y)/240.0,2)}]]
}
proc cs_strength {settings key fallback} {
    if {![dict exists $settings $key]} {return $fallback}
    set value [dict get $settings $key]
    if {![string is double -strict $value] || [catch {expr {min(1.0, max(0.0, double($value)))}} strength]} {return $fallback}
    return $strength
}
proc cs_saved_color {settings fallback args} {
    if {[catch {dict get $settings {*}$args} color] || ![regexp {\A#[0-9a-fA-F]{6}\Z} $color]} {return $fallback}
    return [string toupper $color]
}
proc cs_read_settings {path} {
    set settings [dict create]
    if {$path ne ""} {
        catch {
            if {[file type $path] ne "file" || [file size $path] > 65536} {error "Invalid settings file"}
            set stream [open $path r]
            try {fconfigure $stream -encoding utf-8;set settings [cs_settings_dict [read $stream 65537]]} finally {close $stream}
        }
    }
    return $settings
}
proc cs_apply_theme {path} {
    set settings [cs_read_settings $path]
    set ::cs_language zh-CN
    if {[dict exists $settings language] && [dict exists $::cs_captions [dict get $settings language]]} {
        set ::cs_language [dict get $settings language]
    }
    set selection smoke
    if {[dict exists $settings themeId]} {
        set candidate [dict get $settings themeId]
        if {$candidate eq "custom" || [dict exists $::cs_themes $candidate]} {set selection $candidate}
    }
    set base $selection
    if {$selection eq "custom"} {
        set base smoke
        if {[dict exists $settings customBaseTheme]} {
            set candidate [dict get $settings customBaseTheme]
            if {[dict exists $::cs_themes $candidate]} {set base $candidate}
        }
    }
    lassign [dict get $::cs_themes $base] ::cs_background preset ::cs_text ::cs_muted ::cs_contrast
    set ::cs_primary $preset
    set ::cs_accent $preset
    if {$selection eq "custom"} {
        set ::cs_primary [cs_saved_color $settings $preset primaryColors $base]
        set ::cs_accent [cs_saved_color $settings $::cs_primary manualGlowColors $base]
    } elseif {![dict exists $settings customBaseTheme]} {
        # Apply the same legacy migration as the main window before the settings file is saved again.
        set savedGlow [cs_saved_color $settings $preset accentColor]
        if {[dict exists $settings primaryColors]} {
            set ::cs_primary [cs_saved_color $settings $preset primaryColors $base]
        } else {
            set ::cs_primary $savedGlow
        }
        set ::cs_accent [expr {$savedGlow eq $preset ? $::cs_primary : $savedGlow}]
        if {$::cs_primary ne $preset || $::cs_accent ne $preset} {set selection custom}
    }
    set ::cs_theme_id $selection
    set ::cs_glow [cs_strength $settings glowStrength .7]
    if {[dict exists $settings glowEnabled] && [dict get $settings glowEnabled] eq "false"} {set ::cs_glow 0}
    set ::cs_motion [cs_strength $settings motionStrength 1]
    if {[dict exists $settings animationsEnabled] && [dict get $settings animationsEnabled] eq "false"} {set ::cs_motion 0}
    set ::cs_activity_colors [list $::cs_primary [cs_blend $::cs_background $::cs_primary .65] [cs_blend $::cs_background $::cs_primary .25]]
    .root.canvas delete csBackdrop
    .root.canvas create rectangle 0 0 440 240 -outline {} -fill $::cs_background -tag csBackdrop
    for {set y 1} {$y < 240} {incr y} {.root.canvas create line 1 $y 439 $y -fill [cs_background_at $y] -tag csBackdrop}
    .root.canvas create rectangle 0 0 439 239 -fill {} -outline [cs_blend $::cs_background $::cs_contrast .2] -tag csBackdrop
    .root.canvas lower csBackdrop
    .root.canvas delete csLogo
    catch {image delete csLogoImage}
    image create photo csLogoImage -width 60 -height 60
    for {set y 0} {$y < 60} {incr y} {
        set pixels [list];set background [cs_background_at [expr {$y+31}]]
        set foreground [cs_blend $::cs_primary #FFFFFF [expr {.25*(1.0-$y/60.0)}]]
        set dy [expr {($y-29.5)*($y-29.5)}]
        for {set x 0} {$x < 60} {incr x} {
            set alpha [expr {[lindex $::cs_logo_alpha [expr {$y*60+$x}]]/255.0}]
            set halo [expr {.16*$::cs_glow*max(0,1-(($x-29.5)*($x-29.5)+$dy)/870.0)}]
            set base $background
            if {$halo > 0 && $alpha < 1} {set base [cs_blend $background $::cs_accent $halo]}
            lappend pixels [cs_blend $base $foreground $alpha]
        }
        csLogoImage put [list $pixels] -to 0 $y
    }
    .root.canvas create image 30 31 -anchor nw -image csLogoImage -tag csLogo
    foreach tag {csMainTitle csStage} {.root.canvas itemconfigure $tag -fill $::cs_text}
    foreach tag {csSubtitle csDetails csWaiting} {.root.canvas itemconfigure $tag -fill $::cs_muted}
    if {[info exists ::cs_stage_key]} {cs_refresh_captions}
    if {$::tcl_platform(platform) eq "windows"} {catch {wm iconphoto . -default csLogoImage}}
}
set csSettingsPath ""
if {[info exists env(CLEARSWEEP_APPEARANCE_FILE)]} {
    set csSettingsPath $env(CLEARSWEEP_APPEARANCE_FILE)
} elseif {[info exists env(LOCALAPPDATA)]} {
    set csSettingsPath [file join $env(LOCALAPPDATA) ClearSweep appearance.json]
    # Last verified palette only. The splash never follows a removable drive or interprets its address.
    set csPortable [file join $env(LOCALAPPDATA) ClearSweep PortableProfile.json]
    set csCache [cs_read_settings $csPortable]
    if {[dict exists $csCache portable] && [dict get $csCache portable] eq "true" && [dict exists $csCache target]} {
        set csSettingsPath $csPortable
    }
    unset csCache csPortable
}
cs_apply_theme $csSettingsPath
