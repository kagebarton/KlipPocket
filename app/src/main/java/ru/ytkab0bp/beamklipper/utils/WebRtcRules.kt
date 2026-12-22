package ru.ytkab0bp.beamklipper.utils

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

// The /webrtc signaling the camera server speaks, as in camera-streamer's API,
// free of libwebrtc types so it can be unit-tested. Either the client offers
// ("offer") and we answer, or it sends "request", we offer, and it answers
// ("answer"). Our reply's id names the peer in the later messages.
object WebRtcSignal {
    data class Candidate(val sdpMid: String, val sdpMLineIndex: Int, val candidate: String)

    sealed class Message {
        object Request : Message()
        data class Offer(val sdp: String) : Message()
        data class Answer(val id: String, val sdp: String) : Message()
        data class Candidates(val id: String, val candidates: List<Candidate>) : Message()
    }

    // Null for anything that is not a message we understand: malformed JSON,
    // an unknown type, or a message missing what it needs. Deeply nested JSON
    // overflows org.json's recursive parser with an Error, which would kill
    // the :camera process if it escaped, so it is caught here too.
    fun parse(body: String): Message? = try {
        val json = JSONObject(body)
        val id = json.text("id")
        val sdp = json.text("sdp")
        when (json.text("type")) {
            "request" -> Message.Request
            "offer" -> if (sdp.isEmpty()) null else Message.Offer(sdp)
            "answer" -> if (id.isEmpty() || sdp.isEmpty()) null else Message.Answer(id, sdp)
            "remote_candidate" -> if (id.isEmpty()) null else Message.Candidates(id, candidates(json.optJSONArray("candidates")))
            else -> null
        }
    } catch (e: JSONException) {
        null
    } catch (e: StackOverflowError) {
        null
    }

    // Entries that are not objects, and candidates with no candidate line (the
    // browser's end-of-candidates marker), are skipped.
    private fun candidates(array: JSONArray?): List<Candidate> {
        if (array == null) return emptyList()
        return (0 until array.length()).mapNotNull { i ->
            val entry = array.optJSONObject(i) ?: return@mapNotNull null
            val line = entry.text("candidate")
            if (line.isEmpty()) null else Candidate(entry.text("sdpMid"), entry.optInt("sdpMLineIndex"), line)
        }
    }

    // A missing or null field reads as "", not the string "null".
    private fun JSONObject.text(name: String): String = if (isNull(name)) "" else optString(name)

    // iceServers is empty because WebRTC is LAN-only, but it must be present:
    // Mainsail and Fluidd only send their candidates when the reply has it.
    fun offerReply(id: String, sdp: String): String =
        JSONObject().put("type", "offer").put("sdp", sdp).put("id", id).put("iceServers", JSONArray()).toString()

    fun answerReply(id: String, sdp: String): String =
        JSONObject().put("type", "answer").put("sdp", sdp).put("id", id).toString()

    const val EMPTY_REPLY = "{}"

    // Moves H.264 to the front of an SDP's video codec list. The phone sends with the first
    // codec both sides support, and browsers list VP8 first. This WebRTC build only offers
    // H.264 when a hardware encoder exists, so preferring it keeps encoding off the CPU.
    fun preferH264(sdp: String): String {
        val lines = sdp.split("\r\n")
        val h264 = lines.mapNotNull { Regex("^a=rtpmap:(\\d+) H264/90000").find(it)?.groupValues?.get(1) }.toSet()
        if (h264.isEmpty()) return sdp
        return lines.joinToString("\r\n") { line ->
            if (!line.startsWith("m=video ")) {
                line
            } else {
                // m=video <port> <proto> <payload types...>
                val fields = line.split(" ")
                val payloadTypes = fields.drop(3)
                (fields.take(3) + payloadTypes.filter { it in h264 } + payloadTypes.filterNot { it in h264 })
                    .joinToString(" ")
            }
        }
    }

    // The SDP without the MID header extension. The phone puts MID on its first media packets but
    // never on RTX, and once Firefox has tied a stream to its MID it drops every other SSRC, so no
    // resent packet arrives and each loss freezes the picture until the next keyframe. Without
    // MID, Firefox goes by the SSRCs the SDP lists, RTX's included.
    fun withoutMid(sdp: String): String =
        sdp.split("\r\n")
            .filterNot { it.startsWith("a=extmap:") && it.endsWith(" urn:ietf:params:rtp-hdrext:sdes:mid") }
            .joinToString("\r\n")
}
