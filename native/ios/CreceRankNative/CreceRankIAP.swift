import Foundation
import React
import StoreKit
import UIKit

/// Product IDs: mantener iguales a app/billing/apple_iap.py
private let productIds = [
  "com.crecerank.app.inicial.month",
  "com.crecerank.app.inicial.year",
  "com.crecerank.app.profesional.month",
  "com.crecerank.app.profesional.year",
  "com.crecerank.app.agencia.month",
  "com.crecerank.app.agencia.year",
]

private func planInterval(for productId: String) -> (plan: String, interval: String)? {
  let prefix = "com.crecerank.app."
  guard productId.hasPrefix(prefix) else { return nil }
  let suffix = String(productId.dropFirst(prefix.count))
  let parts = suffix.split(separator: ".")
  guard parts.count == 2 else { return nil }
  return (String(parts[0]), String(parts[1]))
}

private func productPayload(_ product: Product) -> [String: String] {
  var payload: [String: String] = [
    "productId": product.id,
    "displayPrice": product.displayPrice,
    "price": NSDecimalNumber(decimal: product.price).stringValue,
    "currency": product.priceFormatStyle.currencyCode,
  ]
  if let meta = planInterval(for: product.id) {
    payload["plan"] = meta.plan
    payload["interval"] = meta.interval
  }
  return payload
}

private func collectEntitlements() async -> [[String: String]] {
  var rows: [[String: String]] = []
  for await result in Transaction.currentEntitlements {
    var row: [String: String] = ["signedTransaction": result.jwsRepresentation]
    if case .verified(let transaction) = result {
      row["productId"] = transaction.productID
      row["transactionId"] = String(transaction.id)
      await transaction.finish()
    }
    rows.append(row)
  }
  return rows
}

@objc(CreceRankIAP)
class CreceRankIAP: NSObject {
  @objc static func requiresMainQueueSetup() -> Bool { true }

  @objc(getProducts:rejecter:)
  func getProducts(
    _ resolve: @escaping RCTPromiseResolveBlock,
    rejecter reject: @escaping RCTPromiseRejectBlock
  ) {
    Task {
      do {
        let products = try await Product.products(for: productIds)
        resolve(products.map { productPayload($0) })
      } catch {
        reject("iap_products", error.localizedDescription, error)
      }
    }
  }

  @objc(purchase:appAccountToken:resolver:rejecter:)
  func purchase(
    _ productId: String,
    appAccountToken: String,
    resolver resolve: @escaping RCTPromiseResolveBlock,
    rejecter reject: @escaping RCTPromiseRejectBlock
  ) {
    Task {
      do {
        let products = try await Product.products(for: [productId])
        guard let product = products.first else {
          resolve(["status": "unavailable"])
          return
        }
        var options: Set<Product.PurchaseOption> = []
        if let uuid = UUID(uuidString: appAccountToken) {
          options.insert(.appAccountToken(uuid))
        }
        let result = try await product.purchase(options: options)
        switch result {
        case .success(let verification):
          let jws = verification.jwsRepresentation
          switch verification {
          case .verified(let transaction):
            await transaction.finish()
            resolve([
              "status": "purchased",
              "signedTransaction": jws,
              "transactionId": String(transaction.id),
              "productId": transaction.productID,
            ])
          case .unverified(_, let error):
            reject("iap_unverified", error.localizedDescription, nil)
          }
        case .userCancelled:
          resolve(["status": "cancelled"])
        case .pending:
          resolve(["status": "pending"])
        @unknown default:
          resolve(["status": "unknown"])
        }
      } catch {
        reject("iap_purchase", error.localizedDescription, error)
      }
    }
  }

  @objc(restore:rejecter:)
  func restore(
    _ resolve: @escaping RCTPromiseResolveBlock,
    rejecter reject: @escaping RCTPromiseRejectBlock
  ) {
    Task {
      do {
        try await AppStore.sync()
        let rows = await collectEntitlements()
        let payload: [String: Any] = [
          "status": "restored",
          "signedTransactions": rows.compactMap { $0["signedTransaction"] },
        ]
        resolve(payload)
      } catch {
        reject("iap_restore", error.localizedDescription, error)
      }
    }
  }

  @objc(currentEntitlements:rejecter:)
  func currentEntitlements(
    _ resolve: @escaping RCTPromiseResolveBlock,
    rejecter reject: @escaping RCTPromiseRejectBlock
  ) {
    Task {
      let rows = await collectEntitlements()
      let payload: [String: Any] = [
        "status": "current",
        "signedTransactions": rows.compactMap { $0["signedTransaction"] },
      ]
      resolve(payload)
    }
  }

  @objc(showManageSubscriptions:rejecter:)
  func showManageSubscriptions(
    _ resolve: @escaping RCTPromiseResolveBlock,
    rejecter reject: @escaping RCTPromiseRejectBlock
  ) {
    Task { @MainActor in
      let scenes = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
      guard let scene = scenes.first(where: { $0.activationState == .foregroundActive }) ?? scenes.first else {
        reject("iap_manage", "No hay una ventana activa", nil)
        return
      }
      do {
        try await AppStore.showManageSubscriptions(in: scene)
        resolve(["status": "shown"])
      } catch {
        reject("iap_manage", error.localizedDescription, error)
      }
    }
  }
}
