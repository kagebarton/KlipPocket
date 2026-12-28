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

// The answers Firefox and Chrome sent for the phone's offer (phase 8, e4), without their
// fingerprints, ICE passwords and ssrc lines; the header extension lines are from a 2026-12-21 run
class WebRtcSignalMidTest {
    private fun sdp(vararg lines: String) = lines.joinToString("\r\n", postfix = "\r\n")

    private val firefoxAnswer = sdp(
        "v=0",
        "o=mozilla...THIS_IS_SDPARTA-99.0 843972458444292987 0 IN IP4 0.0.0.0",
        "s=-",
        "t=0 0",
        "a=sendrecv",
        "a=extmap-allow-mixed",
        "a=group:BUNDLE 0",
        "a=ice-options:trickle",
        "a=msid-semantic:WMS *",
        "m=video 9 UDP/TLS/RTP/SAVPF 96 97 98 99 35 36 100 101 124 123 127",
        "c=IN IP4 0.0.0.0",
        "a=recvonly",
        "a=extmap:1 urn:ietf:params:rtp-hdrext:toffset",
        "a=extmap:2 http://www.webrtc.org/experiments/rtp-hdrext/abs-send-time",
        "a=extmap:3 urn:3gpp:video-orientation",
        "a=extmap:4 http://www.ietf.org/id/draft-holmer-rmcat-transport-wide-cc-extensions-01",
        "a=extmap:5/recvonly http://www.webrtc.org/experiments/rtp-hdrext/playout-delay",
        "a=extmap:9 urn:ietf:params:rtp-hdrext:sdes:mid",
        "a=extmap-allow-mixed",
        "a=fmtp:35 profile=0;level-idx=9;tier=0",
        "a=fmtp:100 profile-level-id=42e01f;level-asymmetry-allowed=1;packetization-mode=1",
        "a=fmtp:96 max-fs=12288;max-fr=60",
        "a=fmtp:97 apt=96",
        "a=fmtp:98 max-fs=12288;max-fr=60",
        "a=fmtp:99 apt=98",
        "a=fmtp:36 apt=35",
        "a=fmtp:101 apt=100",
        "a=fmtp:123 apt=124",
        "a=ice-ufrag:76975084",
        "a=mid:0",
        "a=rtcp-fb:96 nack",
        "a=rtcp-fb:96 nack pli",
        "a=rtcp-fb:96 ccm fir",
        "a=rtcp-fb:96 goog-remb",
        "a=rtcp-fb:96 transport-cc",
        "a=rtcp-fb:98 nack",
        "a=rtcp-fb:98 nack pli",
        "a=rtcp-fb:98 ccm fir",
        "a=rtcp-fb:98 goog-remb",
        "a=rtcp-fb:98 transport-cc",
        "a=rtcp-fb:35 nack",
        "a=rtcp-fb:35 nack pli",
        "a=rtcp-fb:35 ccm fir",
        "a=rtcp-fb:35 goog-remb",
        "a=rtcp-fb:35 transport-cc",
        "a=rtcp-fb:100 nack",
        "a=rtcp-fb:100 nack pli",
        "a=rtcp-fb:100 ccm fir",
        "a=rtcp-fb:100 goog-remb",
        "a=rtcp-fb:100 transport-cc",
        "a=rtcp-mux",
        "a=rtcp-rsize",
        "a=rtpmap:96 VP8/90000",
        "a=rtpmap:97 rtx/90000",
        "a=rtpmap:98 VP9/90000",
        "a=rtpmap:99 rtx/90000",
        "a=rtpmap:35 AV1/90000",
        "a=rtpmap:36 rtx/90000",
        "a=rtpmap:100 H264/90000",
        "a=rtpmap:101 rtx/90000",
        "a=rtpmap:124 red/90000",
        "a=rtpmap:123 rtx/90000",
        "a=rtpmap:127 ulpfec/90000",
        "a=setup:active"
    )

    private val chromeAnswer = sdp(
        "v=0",
        "o=- 4506879662745969509 2 IN IP4 127.0.0.1",
        "s=-",
        "t=0 0",
        "a=group:BUNDLE 0",
        "a=extmap-allow-mixed",
        "a=msid-semantic: WMS",
        "m=video 9 UDP/TLS/RTP/SAVPF 96 97 98 99 35 36 100 101 124 123 127",
        "c=IN IP4 0.0.0.0",
        "a=rtcp:9 IN IP4 0.0.0.0",
        "a=ice-ufrag:CUnJ",
        "a=ice-options:trickle",
        "a=setup:active",
        "a=mid:0",
        "a=extmap:1 urn:ietf:params:rtp-hdrext:toffset",
        "a=extmap:2 http://www.webrtc.org/experiments/rtp-hdrext/abs-send-time",
        "a=extmap:3 urn:3gpp:video-orientation",
        "a=extmap:4 http://www.ietf.org/id/draft-holmer-rmcat-transport-wide-cc-extensions-01",
        "a=extmap:5 http://www.webrtc.org/experiments/rtp-hdrext/playout-delay",
        "a=extmap:6 http://www.webrtc.org/experiments/rtp-hdrext/video-content-type",
        "a=extmap:7 http://www.webrtc.org/experiments/rtp-hdrext/video-timing",
        "a=extmap:8 http://www.webrtc.org/experiments/rtp-hdrext/color-space",
        "a=extmap:9 urn:ietf:params:rtp-hdrext:sdes:mid",
        "a=extmap:10 urn:ietf:params:rtp-hdrext:sdes:rtp-stream-id",
        "a=extmap:11 urn:ietf:params:rtp-hdrext:sdes:repaired-rtp-stream-id",
        "a=recvonly",
        "a=rtcp-mux",
        "a=rtcp-rsize",
        "a=rtpmap:96 VP8/90000",
        "a=rtcp-fb:96 goog-remb",
        "a=rtcp-fb:96 transport-cc",
        "a=rtcp-fb:96 ccm fir",
        "a=rtcp-fb:96 nack",
        "a=rtcp-fb:96 nack pli",
        "a=rtpmap:97 rtx/90000",
        "a=fmtp:97 apt=96",
        "a=rtpmap:98 VP9/90000",
        "a=rtcp-fb:98 goog-remb",
        "a=rtcp-fb:98 transport-cc",
        "a=rtcp-fb:98 ccm fir",
        "a=rtcp-fb:98 nack",
        "a=rtcp-fb:98 nack pli",
        "a=fmtp:98 profile-id=0",
        "a=rtpmap:99 rtx/90000",
        "a=fmtp:99 apt=98",
        "a=rtpmap:35 AV1/90000",
        "a=rtcp-fb:35 goog-remb",
        "a=rtcp-fb:35 transport-cc",
        "a=rtcp-fb:35 ccm fir",
        "a=rtcp-fb:35 nack",
        "a=rtcp-fb:35 nack pli",
        "a=fmtp:35 level-idx=5;profile=0;tier=0",
        "a=rtpmap:36 rtx/90000",
        "a=fmtp:36 apt=35",
        "a=rtpmap:100 H264/90000",
        "a=rtcp-fb:100 goog-remb",
        "a=rtcp-fb:100 transport-cc",
        "a=rtcp-fb:100 ccm fir",
        "a=rtcp-fb:100 nack",
        "a=rtcp-fb:100 nack pli",
        "a=fmtp:100 level-asymmetry-allowed=1;packetization-mode=1;profile-level-id=42e01f",
        "a=rtpmap:101 rtx/90000",
        "a=fmtp:101 apt=100",
        "a=rtpmap:124 red/90000",
        "a=rtpmap:123 rtx/90000",
        "a=fmtp:123 apt=124",
        "a=rtpmap:127 ulpfec/90000"
    )

    private val midLine = "a=extmap:9 urn:ietf:params:rtp-hdrext:sdes:mid\r\n"

    @Test
    fun `only the mid line leaves either browser's answer`() {
        for (answer in listOf(firefoxAnswer, chromeAnswer)) {
            assertTrue(answer.contains(midLine))
            assertEquals(answer.replace(midLine, ""), WebRtcSignal.withoutMid(answer))
        }
    }

    @Test
    fun `removing mid keeps rtx`() {
        for (answer in listOf(firefoxAnswer, chromeAnswer)) {
            val after = WebRtcSignal.withoutMid(answer)
            assertTrue(after.contains("\r\nm=video 9 UDP/TLS/RTP/SAVPF 96 97 98 99 35 36 100 101 124 123 127\r\n"))
            assertTrue(after.contains("a=rtpmap:101 rtx/90000\r\n"))
            assertTrue(after.contains("a=fmtp:101 apt=100\r\n"))
        }
    }

    @Test
    fun `a mid line with a direction is removed`() {
        val before = sdp(
            "m=video 9 UDP/TLS/RTP/SAVPF 100",
            "a=extmap:9/sendonly urn:ietf:params:rtp-hdrext:sdes:mid",
            "a=mid:0"
        )
        assertEquals(sdp("m=video 9 UDP/TLS/RTP/SAVPF 100", "a=mid:0"), WebRtcSignal.withoutMid(before))
    }

    @Test
    fun `an sdp without the mid extension is unchanged`() {
        val before = sdp("v=0", "a=group:BUNDLE 0", "m=video 9 UDP/TLS/RTP/SAVPF 100", "a=mid:0")
        assertEquals(before, WebRtcSignal.withoutMid(before))
        assertEquals(before.trimEnd(), WebRtcSignal.withoutMid(before.trimEnd()))
    }
}
