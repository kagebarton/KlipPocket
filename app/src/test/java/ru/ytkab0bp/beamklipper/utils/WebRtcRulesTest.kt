package ru.ytkab0bp.beamklipper.utils

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import ru.ytkab0bp.beamklipper.utils.WebRtcSignal.Candidate
import ru.ytkab0bp.beamklipper.utils.WebRtcSignal.Message

class WebRtcSignalParseTest {
    @Test
    fun `a request is read, whatever else it carries`() {
        assertEquals(Message.Request, WebRtcSignal.parse("""{"type":"request"}"""))
        assertEquals(
            Message.Request,
            WebRtcSignal.parse("""{"type":"request","iceServers":[{"urls":"stun:x"}],"keepAlive":true}""")
        )
    }

    @Test
    fun `an offer carries its sdp`() {
        assertEquals(Message.Offer("v=0"), WebRtcSignal.parse("""{"type":"offer","sdp":"v=0"}"""))
    }

    @Test
    fun `an answer carries its id and sdp`() {
        assertEquals(Message.Answer("p1", "v=0"), WebRtcSignal.parse("""{"type":"answer","id":"p1","sdp":"v=0"}"""))
    }

    @Test
    fun `candidates carry the peer id and each candidate`() {
        val body = """{"type":"remote_candidate","id":"p1","candidates":[
            {"candidate":"candidate:1 1 UDP 1 10.0.0.2 5000 typ host","sdpMid":"0","sdpMLineIndex":0},
            {"candidate":"candidate:2 1 UDP 1 10.0.0.2 5001 typ host","sdpMid":"1","sdpMLineIndex":1}]}"""
        assertEquals(
            Message.Candidates("p1", listOf(
                Candidate("0", 0, "candidate:1 1 UDP 1 10.0.0.2 5000 typ host"),
                Candidate("1", 1, "candidate:2 1 UDP 1 10.0.0.2 5001 typ host")
            )),
            WebRtcSignal.parse(body)
        )
    }

    @Test
    fun `candidates skip null entries and empty candidate lines`() {
        val body = """{"type":"remote_candidate","id":"p1","candidates":[
            null, "text", {"candidate":"","sdpMid":"0","sdpMLineIndex":0}, {"sdpMid":"0"},
            {"candidate":"c","sdpMid":"0","sdpMLineIndex":0}]}"""
        assertEquals(Message.Candidates("p1", listOf(Candidate("0", 0, "c"))), WebRtcSignal.parse(body))
    }

    @Test
    fun `a candidate without sdpMid still counts`() {
        val body = """{"type":"remote_candidate","id":"p1","candidates":[{"candidate":"c","sdpMLineIndex":1}]}"""
        assertEquals(Message.Candidates("p1", listOf(Candidate("", 1, "c"))), WebRtcSignal.parse(body))
    }

    @Test
    fun `candidates without a list are an empty list`() {
        assertEquals(Message.Candidates("p1", emptyList()), WebRtcSignal.parse("""{"type":"remote_candidate","id":"p1"}"""))
    }

    @Test
    fun `messages missing what they need are refused`() {
        assertNull(WebRtcSignal.parse("""{"type":"offer"}"""))
        assertNull(WebRtcSignal.parse("""{"type":"offer","sdp":null}"""))
        assertNull(WebRtcSignal.parse("""{"type":"answer","sdp":"v=0"}"""))
        assertNull(WebRtcSignal.parse("""{"type":"answer","id":"p1"}"""))
        assertNull(WebRtcSignal.parse("""{"type":"remote_candidate","candidates":[]}"""))
    }

    @Test
    fun `an unknown or missing type is refused`() {
        assertNull(WebRtcSignal.parse("""{"type":"hangup","id":"p1"}"""))
        assertNull(WebRtcSignal.parse("""{"sdp":"v=0"}"""))
    }

    @Test
    fun `malformed json is refused`() {
        assertNull(WebRtcSignal.parse(""))
        assertNull(WebRtcSignal.parse("not json"))
        assertNull(WebRtcSignal.parse("""{"type":"offer","sdp":"v=0""""))
        assertNull(WebRtcSignal.parse("[1,2]"))
    }

    @Test
    fun `deeply nested json is refused without throwing`() {
        assertNull(WebRtcSignal.parse("[".repeat(30_000)))
        assertNull(WebRtcSignal.parse("""{"type":"offer","sdp":""" + "[".repeat(30_000)))
    }
}

class WebRtcSignalReplyTest {
    @Test
    fun `the offer reply has its type, sdp, id and an empty iceServers list`() {
        val json = JSONObject(WebRtcSignal.offerReply("p1", "v=0\r\n"))
        assertEquals("offer", json.getString("type"))
        assertEquals("v=0\r\n", json.getString("sdp"))
        assertEquals("p1", json.getString("id"))
        // Mainsail and Fluidd only send their candidates when this is present
        assertEquals(0, json.getJSONArray("iceServers").length())
    }

    @Test
    fun `the answer reply has its type, sdp and id`() {
        val json = JSONObject(WebRtcSignal.answerReply("p1", "v=0"))
        assertEquals("answer", json.getString("type"))
        assertEquals("v=0", json.getString("sdp"))
        assertEquals("p1", json.getString("id"))
        assertEquals(3, json.length())
    }

    @Test
    fun `the empty reply is an empty object`() {
        assertEquals(0, JSONObject(WebRtcSignal.EMPTY_REPLY).length())
    }
}

class WebRtcSignalPreferH264Test {
    private fun sdp(vararg lines: String) = lines.joinToString("\r\n", postfix = "\r\n")

    @Test
    fun `h264 moves to the front of the video line in its own order`() {
        val before = sdp(
            "v=0", "m=video 9 UDP/TLS/RTP/SAVPF 96 97 102 103 104",
            "a=rtpmap:96 VP8/90000", "a=rtpmap:97 rtx/90000",
            "a=rtpmap:102 H264/90000", "a=rtpmap:103 rtx/90000", "a=rtpmap:104 H264/90000"
        )
        val after = WebRtcSignal.preferH264(before)
        assertEquals(before.replace("96 97 102 103 104", "102 104 96 97 103"), after)
    }

    @Test
    fun `an sdp without h264 is unchanged`() {
        val before = sdp("v=0", "m=video 9 UDP/TLS/RTP/SAVPF 96 97", "a=rtpmap:96 VP8/90000", "a=rtpmap:97 VP9/90000")
        assertEquals(before, WebRtcSignal.preferH264(before))
    }

    @Test
    fun `the audio line is untouched`() {
        val before = sdp(
            "m=audio 9 UDP/TLS/RTP/SAVPF 111 63", "a=rtpmap:111 opus/48000/2",
            "m=video 9 UDP/TLS/RTP/SAVPF 96 102", "a=rtpmap:96 VP8/90000", "a=rtpmap:102 H264/90000"
        )
        val after = WebRtcSignal.preferH264(before)
        assertTrue(after.contains("m=audio 9 UDP/TLS/RTP/SAVPF 111 63\r\n"))
        assertTrue(after.contains("m=video 9 UDP/TLS/RTP/SAVPF 102 96\r\n"))
    }

    @Test
    fun `every video line is reordered and CRLF is kept`() {
        val before = sdp(
            "m=video 9 UDP/TLS/RTP/SAVPF 96 102", "a=rtpmap:96 VP8/90000", "a=rtpmap:102 H264/90000",
            "m=video 9 UDP/TLS/RTP/SAVPF 96 102", "a=rtpmap:96 VP8/90000", "a=rtpmap:102 H264/90000"
        )
        val after = WebRtcSignal.preferH264(before)
        assertEquals(2, Regex("m=video 9 UDP/TLS/RTP/SAVPF 102 96\r\n").findAll(after).count())
        assertTrue(after.endsWith("\r\n"))
        assertEquals(before.length, after.length)
        assertTrue(!after.replace("\r\n", "").contains("\n"))
    }
}
