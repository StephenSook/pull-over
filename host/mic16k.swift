// mic16k "<device name>": the named macOS microphone as 16 kHz mono s16le on stdout (AVAudioEngine).
//
// host/framed_send.py --mic builds it (swiftc, into build-host/) and reads it. ffmpeg's
// avfoundation input delivered about 89% of real time on this Mac (no warning printed), which
// leaves gaps in a live feed; AVAudioEngine kept up. Mac only; needs the microphone permission.
import AVFoundation
import CoreAudio
import Foundation

func deviceID(_ name: String) -> AudioDeviceID? {
    var a = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyDevices, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
    var size: UInt32 = 0
    AudioObjectGetPropertyDataSize(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, &size)
    var ids = [AudioDeviceID](repeating: 0, count: Int(size) / MemoryLayout<AudioDeviceID>.size)
    AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &a, 0, nil, &size, &ids)
    for id in ids {
        var na = AudioObjectPropertyAddress(mSelector: kAudioObjectPropertyName, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        var cf: Unmanaged<CFString>?
        var s = UInt32(MemoryLayout<Unmanaged<CFString>?>.size)
        if AudioObjectGetPropertyData(id, &na, 0, nil, &s, &cf) == 0, let n = cf?.takeRetainedValue() as String?, n == name { return id }
    }
    return nil
}

guard CommandLine.arguments.count == 2, let dev = deviceID(CommandLine.arguments[1]) else {
    FileHandle.standardError.write("usage: mic16k \"<microphone name>\" (device not found)\n".data(using: .utf8)!); exit(2)
}
let engine = AVAudioEngine()
let input = engine.inputNode
var d = dev
let st = AudioUnitSetProperty(input.audioUnit!, kAudioOutputUnitProperty_CurrentDevice, kAudioUnitScope_Global, 0, &d, UInt32(MemoryLayout<AudioDeviceID>.size))
if st != 0 { FileHandle.standardError.write("cannot select device (\(st))\n".data(using: .utf8)!); exit(1) }
// The raw microphone, never Apple's voice processing (echo cancellation, noise suppression and
// gain control would change the song and the siren before the gate sees them). AVAudioEngine
// leaves it off unless asked; this refuses to run if it is on.
if input.isVoiceProcessingEnabled {
    FileHandle.standardError.write("mic16k: voice processing is on; refusing (the raw microphone is needed)\n".data(using: .utf8)!); exit(1)
}
let inFmt = input.inputFormat(forBus: 0)
let outFmt = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true)!
let conv = AVAudioConverter(from: inFmt, to: outFmt)!
let out = FileHandle.standardOutput
signal(SIGPIPE, SIG_IGN)
input.installTap(onBus: 0, bufferSize: 4800, format: inFmt) { buf, _ in
    let cap = AVAudioFrameCount(Double(buf.frameLength) * 16000 / inFmt.sampleRate) + 16
    guard let ob = AVAudioPCMBuffer(pcmFormat: outFmt, frameCapacity: cap) else { return }
    var fed = false
    var err: NSError?
    conv.convert(to: ob, error: &err) { _, status in
        if fed { status.pointee = .noDataNow; return nil }
        fed = true; status.pointee = .haveData; return buf
    }
    if ob.frameLength > 0, let p = ob.int16ChannelData {
        let data = Data(bytes: p[0], count: Int(ob.frameLength) * 2)
        do { try out.write(contentsOf: data) } catch { exit(0) }
    }
}
FileHandle.standardError.write("mic16k: \(CommandLine.arguments[1]) at \(inFmt.sampleRate) Hz -> 16000 Hz mono s16le; voice processing off (isVoiceProcessingEnabled=\(input.isVoiceProcessingEnabled))\n".data(using: .utf8)!)
try engine.start()
RunLoop.main.run()
