// Writes the audio of a clip as raw little-endian float32, mono, 16 kHz.
//   extract_audio CLIP OUT.f32
// Built on demand by data/audio_sync.py into data/.build/. Needed because there is no ffmpeg on the Mac.
import AVFoundation
import Foundation

let a = CommandLine.arguments
guard a.count == 3 else {
    FileHandle.standardError.write("usage: extract_audio CLIP OUT.f32\n".data(using: .utf8)!)
    exit(2)
}
let asset = AVURLAsset(url: URL(fileURLWithPath: a[1]))
let sem = DispatchSemaphore(value: 0)
var tracks: [AVAssetTrack] = []
asset.loadTracks(withMediaType: .audio) { t, _ in tracks = t ?? []; sem.signal() }
sem.wait()
guard let track = tracks.first else {
    FileHandle.standardError.write("no audio track\n".data(using: .utf8)!)
    exit(3)
}
let reader = try AVAssetReader(asset: asset)
let settings: [String: Any] = [
    AVFormatIDKey: kAudioFormatLinearPCM,
    AVSampleRateKey: 16000,
    AVNumberOfChannelsKey: 1,
    AVLinearPCMBitDepthKey: 32,
    AVLinearPCMIsFloatKey: true,
    AVLinearPCMIsBigEndianKey: false,
    AVLinearPCMIsNonInterleaved: false,
]
let out = AVAssetReaderTrackOutput(track: track, outputSettings: settings)
reader.add(out)
guard reader.startReading() else {
    FileHandle.standardError.write("cannot read: \(String(describing: reader.error))\n".data(using: .utf8)!)
    exit(4)
}
FileManager.default.createFile(atPath: a[2], contents: nil)
let fh = try FileHandle(forWritingTo: URL(fileURLWithPath: a[2]))
while let buf = out.copyNextSampleBuffer() {
    if let bb = CMSampleBufferGetDataBuffer(buf) {
        var len = 0
        var ptr: UnsafeMutablePointer<Int8>? = nil
        CMBlockBufferGetDataPointer(bb, atOffset: 0, lengthAtOffsetOut: nil, totalLengthOut: &len, dataPointerOut: &ptr)
        if let p = ptr { fh.write(Data(bytes: p, count: len)) }
    }
}
fh.closeFile()
// Audio start offset relative to the video track start, so the caller can correct for it.
let aStart = track.timeRange.start.seconds
print("audio_track_start_s \(aStart)")
