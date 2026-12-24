package com.grabbit.android.core

import com.grabbit.android.core.HeldAction.Kind
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PageLinksTest {
    @Test fun addOnsAreInstalledNotKept() {
        assertTrue(PageLinks.isAddOn("https://a.example/f/x.xpi?v=1", ""))
        assertTrue(PageLinks.isAddOn("https://a.example/get", "application/x-xpinstall; q=1"))
        assertFalse(PageLinks.isAddOn("https://a.example/x.zip", "application/zip"))
    }

    @Test fun theNameComesFromTheHeaderThenTheAddress() {
        assertEquals("a b.zip", PageLinks.fileName("https://a.example/get?id=1", "attachment; filename=\"a b.zip\""))
        assertEquals("né.pdf", PageLinks.fileName("https://a.example/x", "attachment; filename=n.pdf; filename*=UTF-8''n%C3%A9.pdf"))
        assertEquals("my file.zip", PageLinks.fileName("https://a.example/d/my%20file.zip?t=1", null))
        assertEquals("_.._x", PageLinks.fileName("https://a.example/x", "attachment; filename=\"/../x\""))
        assertEquals("", PageLinks.fileName("https://a.example/", null))
    }

    @Test fun refererAsABrowserSendsIt() {
        val page = "https://a.example/watch?x=1#top"
        assertEquals("https://a.example/watch?x=1", PageLinks.referer(page, "https://a.example/f.zip"))
        assertEquals("https://a.example/", PageLinks.referer(page, "https://cdn.example/f.zip"))
        assertNull(PageLinks.referer(page, "http://cdn.example/f.zip"))
        assertNull(PageLinks.referer("about:blank", "https://a.example/f.zip"))
        assertNull(PageLinks.referer(null, "https://a.example/f.zip"))
    }

    @Test fun theMenuForALinkedPicture() {
        val actions = PageLinks.actions(HeldElement("https://a.example/page", "https://a.example/p.jpg", "image"))
        assertEquals(listOf(Kind.DOWNLOAD_LINK, Kind.DOWNLOAD_MEDIA, Kind.OPEN, Kind.COPY), actions.map { it.kind })
        assertEquals("Download image", actions[1].label)
        assertEquals("https://a.example/page", actions[2].url)
    }

    @Test fun onlyWebAddressesGetAMenu() {
        assertEquals(emptyList<HeldAction>(), PageLinks.actions(HeldElement("javascript:void(0)", "blob:https://a.example/1")))
        val video = PageLinks.actions(HeldElement(null, "https://a.example/v.mp4", "video"))
        assertEquals(listOf("Download video", "Open in new tab", "Copy link"), video.map { it.label })
    }
}
