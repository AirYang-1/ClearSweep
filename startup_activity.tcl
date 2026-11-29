# Activity feedback runs on the bootloader's Tcl event loop, including extraction.
# The dots do not represent a completion percentage.
font create csStatusFont -family {Microsoft YaHei UI} -size -15
font create csActivityFont -family {Microsoft YaHei UI} -size -12
.root.canvas create text 33 146 -anchor sw -fill #E7DEEE -font csStatusFont -tag csStage -text "\u6b63\u5728\u51c6\u5907\u542f\u52a8\u2026"
.root.canvas create text 84 204 -anchor sw -fill #AEA3BC -font csActivityFont -text "\u542f\u52a8\u4e2d\uff0c\u8bf7\u7a0d\u5019"
for {set i 0} {$i < 3} {incr i} {
    set x [expr {34 + $i * 14}]
    .root.canvas create oval $x 197 [expr {$x+6}] 203 -outline {} -fill #54405F -tag csDot$i
}
set ::cs_activity_phase 0
set ::cs_stage_rank 0
proc cs_activity_tick {} {
    if {![winfo exists .root.canvas]} {return}
    for {set i 0} {$i < 3} {incr i} {
        set color [lindex $::cs_activity_colors [expr {($i-$::cs_activity_phase+3)%3}]]
        .root.canvas itemconfigure csDot$i -fill $color
    }
    set ::cs_activity_phase [expr {($::cs_activity_phase+1)%3}]
    set ::cs_activity_timer [after 140 cs_activity_tick]
}
proc cs_stage_update {name index operation} {
    global status_text
    switch -exact -- $status_text {
        cs:components {set rank 1;set label "\u6b63\u5728\u52a0\u8f7d\u754c\u9762\u7ec4\u4ef6\u2026"}
        cs:interface  {set rank 2;set label "\u6b63\u5728\u6784\u5efa\u4e3b\u754c\u9762\u2026"}
        cs:window     {set rank 3;set label "\u6b63\u5728\u663e\u793a\u4e3b\u7a97\u53e3\u2026"}
        default       {set rank 0;set label "\u6b63\u5728\u51c6\u5907\u8fd0\u884c\u6587\u4ef6\u2026"}
    }
    # Delayed extraction notifications cannot replace a later application stage.
    if {$rank >= $::cs_stage_rank} {
        set ::cs_stage_rank $rank
        .root.canvas itemconfigure csStage -text $label
    }
}
trace add variable status_text write cs_stage_update
cs_activity_tick
