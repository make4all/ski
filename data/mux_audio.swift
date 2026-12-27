// Adds the audio of an original clip (a time window of it) to a silent video file.
//   mux_audio VIDEO_ONLY.mp4 AUDIO_SOURCE START_SECONDS DURATION_SECONDS OUT.mp4
// Built on demand by render_review_videos.py into data/.build/. Part of the repo so no media tool lives in /tmp.
import AVFoundation
import Foundation

let a = CommandLine.arguments
guard a.count == 6, let start = Double(a[3]), let dur = Double(a[4]) else {
    FileHandle.standardError.write("usage: mux_audio VIDEO AUDIO_SRC START DUR OUT\n".data(using: .utf8)!)
    exit(2)
}
let vAsset = AVURLAsset(url: URL(fileURLWithPath: a[1]))
let aAsset = AVURLAsset(url: URL(fileURLWithPath: a[2]))
let comp = AVMutableComposition()
let vSem = DispatchSemaphore(value: 0)
var vTracks: [AVAssetTrack] = []
var aTracks: [AVAssetTrack] = []
vAsset.loadTracks(withMediaType: .video) { t, _ in vTracks = t ?? []; vSem.signal() }
vSem.wait()
aAsset.loadTracks(withMediaType: .audio) { t, _ in aTracks = t ?? []; vSem.signal() }
vSem.wait()
guard let vt = vTracks.first,
      let cv = comp.addMutableTrack(withMediaType: .video, preferredTrackID: kCMPersistentTrackID_Invalid) else {
    FileHandle.standardError.write("no video track\n".data(using: .utf8)!)
    exit(3)
}
let vDur = vAsset.duration
try cv.insertTimeRange(CMTimeRange(start: .zero, duration: vDur), of: vt, at: .zero)
if let at = aTracks.first, let ca = comp.addMutableTrack(withMediaType: .audio, preferredTrackID: kCMPersistentTrackID_Invalid) {
    let s = CMTime(seconds: start, preferredTimescale: 600)
    let avail = CMTimeSubtract(aAsset.duration, s)
    let want = CMTime(seconds: min(dur, CMTimeGetSeconds(vDur)), preferredTimescale: 600)
    let d = CMTimeMinimum(avail, want)
    if CMTimeGetSeconds(d) > 0 { try ca.insertTimeRange(CMTimeRange(start: s, duration: d), of: at, at: .zero) }
}
let out = URL(fileURLWithPath: a[5])
try? FileManager.default.removeItem(at: out)
func export(_ preset: String) -> Bool {
    guard let ex = AVAssetExportSession(asset: comp, presetName: preset) else { return false }
    ex.outputURL = out
    ex.outputFileType = .mp4
    let sem = DispatchSemaphore(value: 0)
    ex.exportAsynchronously { sem.signal() }
    sem.wait()
    if ex.status != .completed {
        FileHandle.standardError.write("export (\(preset)) failed: \(String(describing: ex.error))\n".data(using: .utf8)!)
        try? FileManager.default.removeItem(at: out)
        return false
    }
    return true
}
if !export(AVAssetExportPresetPassthrough) && !export(AVAssetExportPresetHighestQuality) { exit(4) }
