import AVFoundation
import CallKit
import Flutter
import UIKit
import AuthenticationServices

/// Short interface sounds. They mix with whatever else is playing, keep quiet when the phone is on silent, and
/// stay out of the way of a call (which owns the audio while it is on).
final class AfhSounds {
  static let shared = AfhSounds()
  private var playing: [AVAudioPlayer] = []

  func play(_ wav: Data) {
    let session = AVAudioSession.sharedInstance()
    if session.category == .soloAmbient {
      try? session.setCategory(.ambient, options: [.mixWithOthers])
    } else if session.category != .ambient {
      return
    }
    playing.removeAll { !$0.isPlaying }
    guard let p = try? AVAudioPlayer(data: wav) else { return }
    p.prepareToPlay()
    p.play()
    playing.append(p)
  }
}

/// A call with the user's agent, as the phone knows calls (CallKit). While it is on, the system keeps the app
/// running behind other apps and shows the call in the Dynamic Island, the status bar and on the lock screen, where
/// it can be muted or hung up. The sound itself is the WebRTC connection the Flutter side holds.
final class CallLine: NSObject, CXProviderDelegate {
  static let shared = CallLine()
  var channel: FlutterMethodChannel?
  private var provider: CXProvider?
  private let controller = CXCallController()
  private var id: UUID?

  private func ready() -> CXProvider {
    if let p = provider { return p }
    let c: CXProviderConfiguration
    if #available(iOS 14.0, *) { c = CXProviderConfiguration() } else { c = CXProviderConfiguration(localizedName: "AFH") }
    c.supportsVideo = false
    c.maximumCallGroups = 1
    c.maximumCallsPerCallGroup = 1
    c.supportedHandleTypes = [.generic]
    c.includesCallsInRecents = false
    let p = CXProvider(configuration: c)
    p.setDelegate(self, queue: nil)
    provider = p
    return p
  }

  /// It rings: the phone is told a call to `name` is going out.
  func start(_ name: String, done: @escaping (Bool) -> Void) {
    if id != nil { return done(true) }
    let p = ready()
    let uuid = UUID()
    let action = CXStartCallAction(call: uuid, handle: CXHandle(type: .generic, value: name))
    action.isVideo = false
    controller.request(CXTransaction(action: action)) { [weak self] error in
      DispatchQueue.main.async {
        guard let self = self, error == nil else { return done(false) }
        self.id = uuid
        let update = CXCallUpdate()
        update.remoteHandle = CXHandle(type: .generic, value: name)
        update.localizedCallerName = name
        update.hasVideo = false
        update.supportsHolding = false
        update.supportsGrouping = false
        update.supportsUngrouping = false
        update.supportsDTMF = false
        p.reportCall(with: uuid, updated: update)
        p.reportOutgoingCall(with: uuid, startedConnectingAt: Date())
        done(true)
      }
    }
  }

  /// It picked up: the call's clock starts.
  func connected() {
    if let uuid = id { provider?.reportOutgoingCall(with: uuid, connectedAt: Date()) }
  }

  /// Hung up in the app.
  func end() {
    guard let uuid = id else { return }
    id = nil
    controller.request(CXTransaction(action: CXEndCallAction(call: uuid))) { [weak self] error in
      if error != nil { self?.provider?.reportCall(with: uuid, endedAt: Date(), reason: .remoteEnded) }
    }
  }

  func providerDidReset(_ provider: CXProvider) {
    if id != nil {
      id = nil
      channel?.invokeMethod("hangup", arguments: nil)
    }
  }

  func provider(_ provider: CXProvider, perform action: CXStartCallAction) {
    // the call's sound goes both ways, as a voice chat (the WebRTC connection sets its own when it starts)
    try? AVAudioSession.sharedInstance().setCategory(.playAndRecord, mode: .voiceChat, options: [.allowBluetooth, .defaultToSpeaker])
    action.fulfill()
  }

  func provider(_ provider: CXProvider, perform action: CXEndCallAction) {
    // hung up outside the app: the Dynamic Island, the lock screen, a headset
    if id == action.callUUID {
      id = nil
      channel?.invokeMethod("hangup", arguments: nil)
    }
    action.fulfill()
  }

  func provider(_ provider: CXProvider, perform action: CXSetMutedCallAction) {
    channel?.invokeMethod("mute", arguments: action.isMuted)
    action.fulfill()
  }

  func provider(_ provider: CXProvider, didActivate audioSession: AVAudioSession) {
    tellWebRTC("audioSessionDidActivate:", audioSession)
  }

  func provider(_ provider: CXProvider, didDeactivate audioSession: AVAudioSession) {
    tellWebRTC("audioSessionDidDeactivate:", audioSession)
  }

  /// WebRTC keeps count of who holds the phone's sound: it is told when the system gives it to this call and takes
  /// it back. Asked for by name, so this file builds whatever the WebRTC library calls its classes.
  private func tellWebRTC(_ what: String, _ session: AVAudioSession) {
    let shared = NSSelectorFromString("sharedInstance"), sel = NSSelectorFromString(what)
    for name in ["RTCAudioSession", "LKRTCAudioSession"] {
      guard let cls = NSClassFromString(name) as? NSObject.Type, cls.responds(to: shared),
            let one = cls.perform(shared)?.takeUnretainedValue() as? NSObject, one.responds(to: sel) else { continue }
      _ = one.perform(sel, with: session)
      return
    }
  }
}

/// Sign-in pages in Safari's own sign-in sheet: it shares Safari's cookies, so accounts the person
/// is already signed in to there are used, and AFH stays in front to hear the localhost redirect.
/// The redirect goes to http://localhost, never to this scheme, so AFH closes the sheet itself.
final class WebSignIn: NSObject, ASWebAuthenticationPresentationContextProviding {
  static let shared = WebSignIn()
  private var session: ASWebAuthenticationSession?

  func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
    for case let scene as UIWindowScene in UIApplication.shared.connectedScenes {
      if let w = scene.windows.first(where: { $0.isKeyWindow }) ?? scene.windows.first { return w }
    }
    return ASPresentationAnchor()
  }

  func open(_ url: URL) -> Bool {
    session?.cancel()
    let s = ASWebAuthenticationSession(url: url, callbackURLScheme: "afh-signin") { [weak self] _, _ in
      self?.session = nil
    }
    s.presentationContextProvider = self
    s.prefersEphemeralWebBrowserSession = false
    session = s
    return s.start()
  }

  func close() {
    session?.cancel()
    session = nil
  }
}

@main
@objc class AppDelegate: FlutterAppDelegate, FlutterImplicitEngineDelegate {
  override func application(
    _ application: UIApplication,
    didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?
  ) -> Bool {
    return super.application(application, didFinishLaunchingWithOptions: launchOptions)
  }

  func didInitializeImplicitFlutterEngine(_ engineBridge: FlutterImplicitEngineBridge) {
    GeneratedPluginRegistrant.register(with: engineBridge.pluginRegistry)
    // a picture copied in another app, for "Paste the copied picture"
    FlutterMethodChannel(name: "afh/clipboard", binaryMessenger: engineBridge.applicationRegistrar.messenger())
      .setMethodCallHandler { call, result in
        switch call.method {
        case "has": result(UIPasteboard.general.hasImages)
        case "get":
          if let data = UIPasteboard.general.image?.jpegData(compressionQuality: 0.88) {
            result(FlutterStandardTypedData(bytes: data))
          } else {
            result(nil)
          }
        default: result(FlutterMethodNotImplemented)
        }
      }
    // AFH's own sounds: the app makes each one as a few notes and hands the sound over to be played
    FlutterMethodChannel(name: "afh/sound", binaryMessenger: engineBridge.applicationRegistrar.messenger())
      .setMethodCallHandler { call, result in
        if call.method == "play", let wav = ((call.arguments as? [String: Any])?["wav"] as? FlutterStandardTypedData)?.data {
          AfhSounds.shared.play(wav)
        }
        result(nil)
      }
    let calls = FlutterMethodChannel(name: "afh/call", binaryMessenger: engineBridge.applicationRegistrar.messenger())
    CallLine.shared.channel = calls
    calls.setMethodCallHandler { call, result in
      switch call.method {
      case "start":
        let name = ((call.arguments as? [String: Any])?["name"] as? String) ?? "AFH"
        CallLine.shared.start(name) { ok in result(ok) }
      case "connected":
        CallLine.shared.connected()
        result(nil)
      case "end":
        CallLine.shared.end()
        result(nil)
      default: result(FlutterMethodNotImplemented)
      }
    }
    FlutterMethodChannel(name: "afh/websignin", binaryMessenger: engineBridge.applicationRegistrar.messenger())
      .setMethodCallHandler { call, result in
        switch call.method {
        case "open":
          guard let raw = (call.arguments as? [String: Any])?["url"] as? String,
                let url = URL(string: raw), url.scheme == "https" else { return result(false) }
          result(WebSignIn.shared.open(url))
        case "close":
          WebSignIn.shared.close()
          result(nil)
        default: result(FlutterMethodNotImplemented)
        }
      }
    FlutterMethodChannel(name: "afh/keyboard", binaryMessenger: engineBridge.applicationRegistrar.messenger())
      .setMethodCallHandler { call, result in
        if call.method == "awake" {
          // a call is running: the screen does not dim
          UIApplication.shared.isIdleTimerDisabled = ((call.arguments as? [String: Any])?["on"] as? Bool) ?? false
          return result(nil)
        }
        for case let scene as UIWindowScene in UIApplication.shared.connectedScenes {
          for window in scene.windows { window.endEditing(true) }
        }
        result(nil)
      }
  }
}
