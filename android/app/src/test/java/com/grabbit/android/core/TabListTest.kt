package com.grabbit.android.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TabListTest {
    private val three = TabList().open("a").open("b").open("c")

    @Test fun openingShowsTheNewTabUnlessAskedNotTo() {
        assertEquals(3L, three.activeId)
        assertEquals("c", three.active?.url)
        assertEquals(3L, three.open("d", select = false).activeId)
        assertEquals(1L, TabList().open("a", select = false).activeId)
    }

    @Test fun selectingAnUnknownTabChangesNothing() {
        assertEquals("a", three.select(1).active?.url)
        assertEquals(three, three.select(99))
    }

    @Test fun closingTheShownTabShowsItsNeighbour() {
        assertEquals("c", three.select(2).close(2).active?.url)
        assertEquals("b", three.close(3).active?.url)
        assertEquals("c", three.close(1).active?.url)
        val none = TabList().open("a").close(1)
        assertNull(none.active)
        assertEquals(0L, none.activeId)
    }

    @Test fun idsAreNeverReused() {
        assertEquals(listOf(1L, 2L, 4L), three.close(3).open("d").tabs.map { it.id })
    }

    @Test fun updateKeepsTheIdAndOnlyTouchesThatTab() {
        val changed = three.update(2) { it.copy(id = 50, title = "Two") }
        assertEquals(listOf("", "Two", ""), changed.tabs.map { it.title })
        assertEquals(listOf(1L, 2L, 3L), changed.tabs.map { it.id })
        assertEquals(three, three.update(99) { it.copy(title = "x") })
    }
}
