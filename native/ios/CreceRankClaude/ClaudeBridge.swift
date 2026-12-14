import Foundation
import ClaudeForFoundationModels
import FoundationModels

/// Runs inside a framework whose deployment target is iOS 27, so the main
/// app can stay on iOS 15 and load this only when the OS supports it.
@objc(ClaudeBridge)
public final class ClaudeBridge: NSObject {
  public static let clientID = "clid_01XwVHPZ6aTN2jQaqceSho5s"

  private static let model = ClaudeLanguageModel(
    name: .sonnet5,
    auth: .appAttest(clientID: clientID)
  )

  @objc public static func prepare() {
    Task {
      do {
        try await model.authenticateIfNeeded()
      } catch {
        NSLog("Claude App Attest unavailable: \(error.localizedDescription)")
      }
    }
  }

  @objc(respond:completion:)
  public static func respond(_ prompt: String, completion: @escaping (String?, NSError?) -> Void) {
    Task {
      do {
        let session = LanguageModelSession(model: model)
        let response = try await session.respond(to: prompt)
        completion(response.content, nil)
      } catch {
        completion(nil, error as NSError)
      }
    }
  }
}
