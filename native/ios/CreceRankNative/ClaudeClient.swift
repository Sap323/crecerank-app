import Darwin
import Foundation
import ObjectiveC

enum ClaudeClientError: Error {
  case unavailable
}

/// Loads the iOS 27 Claude framework at runtime. On earlier systems this is a no-op.
enum ClaudeClient {
  static let clientID = "clid_01XwVHPZ6aTN2jQaqceSho5s"

  static func prepare() {
    guard #available(iOS 27, *) else { return }
    guard let bridge = bridgeClass() else { return }
    let selector = NSSelectorFromString("prepare")
    guard let method = class_getClassMethod(bridge, selector) else { return }
    typealias PrepareIMP = @convention(c) (AnyClass, Selector) -> Void
    let prepare = unsafeBitCast(method_getImplementation(method), to: PrepareIMP.self)
    prepare(bridge, selector)
  }

  @available(iOS 27, *)
  static func respond(to prompt: String) async throws -> String {
    guard let bridge = bridgeClass() else { throw ClaudeClientError.unavailable }
    let selector = NSSelectorFromString("respond:completion:")
    guard let method = class_getClassMethod(bridge, selector) else {
      throw ClaudeClientError.unavailable
    }
    typealias RespondIMP = @convention(c) (
      AnyClass,
      Selector,
      NSString,
      @escaping @convention(block) (NSString?, NSError?) -> Void
    ) -> Void
    let respond = unsafeBitCast(method_getImplementation(method), to: RespondIMP.self)
    return try await withCheckedThrowingContinuation { continuation in
      respond(bridge, selector, prompt as NSString) { text, error in
        if let error {
          continuation.resume(throwing: error)
          return
        }
        continuation.resume(returning: (text as String?) ?? "")
      }
    }
  }

  private static func bridgeClass() -> AnyClass? {
    guard #available(iOS 27, *) else { return nil }
    guard dlopen("@rpath/CreceRankClaude.framework/CreceRankClaude", RTLD_NOW) != nil else {
      if let message = dlerror() {
        NSLog("Claude framework unavailable: %s", message)
      }
      return nil
    }
    return NSClassFromString("ClaudeBridge")
  }
}
