package com.grabbit.android.core

/** The screen is held on only while the user wants it AND something is actively downloading. */
fun shouldKeepScreenOn(enabled: Boolean, activeCount: Int): Boolean = enabled && activeCount > 0
