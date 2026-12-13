# Activity feedback runs on the bootloader's Tcl event loop, including extraction.
# The dots do not represent a completion percentage.
font create csStatusFont -family {Microsoft YaHei UI} -size -15
font create csActivityFont -family {Microsoft YaHei UI} -size -12
font create csTitleFont -family {Microsoft YaHei UI} -size -27 -weight bold
.root.canvas create text 104 70 -anchor sw -fill $::cs_text -font csTitleFont -tag csMainTitle -text "ClearSweep"
.root.canvas create text 105 90 -anchor sw -fill $::cs_muted -font csActivityFont -tag csSubtitle
.root.canvas create text 33 146 -anchor sw -fill $::cs_text -font csStatusFont -tag csStage
.root.canvas create text 33 176 -anchor sw -fill $::cs_muted -font csActivityFont -tag csDetails
.root.canvas create text 84 204 -anchor sw -fill $::cs_muted -font csActivityFont -tag csWaiting
proc cs_caption {key} {return [dict get $::cs_captions $::cs_language $key]}
proc cs_refresh_captions {} {
    .root.canvas itemconfigure csSubtitle -text "[cs_caption subtitle]  \u00b7  v$::cs_version"
    .root.canvas itemconfigure csStage -text [cs_caption $::cs_stage_key]
    .root.canvas itemconfigure csDetails -text [cs_caption details]
    .root.canvas itemconfigure csWaiting -text [cs_caption waiting]
}
set ::cs_stage_key initial
cs_refresh_captions
for {set i 0} {$i < 3} {incr i} {
    set x [expr {34 + $i * 14}]
    .root.canvas create oval $x 197 [expr {$x+6}] 203 -outline {} -fill #54405F -tag csDot$i
}
set ::cs_activity_phase 0
set ::cs_stage_rank 0
set ::cs_edge_items {}
for {set i 0} {$i < 9} {incr i} {
    lappend ::cs_edge_items [.root.canvas create line 0 2 0 2 -width 2 -state hidden -tag csEdgeGlow]
}
proc cs_edge_tick {} {
    if {![winfo exists .root.canvas]} {return}
    set elapsed [expr {[clock milliseconds]-$::cs_edge_start}]
    set fraction [expr {double($elapsed)/$::cs_edge_duration}]
    if {$fraction >= 1 || $::cs_motion <= 0 || $::cs_glow <= 0} {
        .root.canvas itemconfigure csEdgeGlow -state hidden
        unset -nocomplain ::cs_edge_timer
        return
    }
    set center [expr {-62+564*$fraction}]
    set fade [expr {sin(3.14159265*$fraction)*$::cs_glow}]
    set background [cs_background_at 2]
    set index 0
    foreach segment $::cs_edge_items {
        set x [expr {$center+14*($index-4.5)}]
        set left [expr {max(10,$x)}]
        set right [expr {min(430,$x+14)}]
        if {$left < $right} {
            set weight [expr {$fade*pow(1-abs($index-4)/5.0,2)}]
            .root.canvas coords $segment $left 2 $right 2
            .root.canvas itemconfigure $segment -state normal -fill [cs_blend $background $::cs_accent $weight]
        } else {
            .root.canvas itemconfigure $segment -state hidden
        }
        incr index
    }
    set ::cs_edge_timer [after 20 cs_edge_tick]
}
proc cs_start_edge {} {
    if {[info exists ::cs_edge_timer]} {
        after cancel $::cs_edge_timer
        unset ::cs_edge_timer
    }
    .root.canvas itemconfigure csEdgeGlow -state hidden
    if {$::cs_motion <= 0 || $::cs_glow <= 0} {return}
    set ::cs_edge_start [clock milliseconds]
    set ::cs_edge_duration [expr {max(140,int(510*$::cs_motion))}]
    cs_edge_tick
}
proc cs_activity_tick {} {
    if {![winfo exists .root.canvas]} {return}
    for {set i 0} {$i < 3} {incr i} {
        set color [lindex $::cs_activity_colors [expr {($i-$::cs_activity_phase+3)%3}]]
        .root.canvas itemconfigure csDot$i -fill $color
    }
    set ::cs_activity_phase [expr {($::cs_activity_phase+1)%3}]
    if {$::cs_motion > 0} {
        set ::cs_activity_timer [after [expr {int(140+160*(1-$::cs_motion))}] cs_activity_tick]
    }
}
proc cs_stage_update {name index operation} {
    global status_text
    switch -exact -- $status_text {
        cs:components {set rank 1;set key components}
        cs:interface  {set rank 2;set key interface}
        cs:window     {set rank 3;set key window}
        default       {set rank 0;set key files}
    }
    # Delayed extraction notifications cannot replace a later application stage.
    if {$rank >= $::cs_stage_rank} {
        if {$rank > $::cs_stage_rank} {cs_start_edge}
        set ::cs_stage_rank $rank
        set ::cs_stage_key $key
        .root.canvas itemconfigure csStage -text [cs_caption $key]
    }
}
trace add variable status_text write cs_stage_update
cs_activity_tick
cs_start_edge
