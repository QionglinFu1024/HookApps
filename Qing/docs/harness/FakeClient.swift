// Stand-in for the host's QNetwork.QNetworkClient (Qing iOS 1.7.4).
// Same module name and class name as the real framework, and the same method
// signature, so the mangled symbols are byte-identical:
//   _$s8QNetwork0A6ClientC14applySignature2toy10Foundation10URLRequestVz_tF
//   _$s8QNetwork0A6ClientC6sharedACvgZ
// The body mirrors what the real signer touches (allHTTPHeaderFields getter,
// three setValue calls, httpMethod / url / httpBody getters) without CryptoKit.
import Foundation

public final class QNetworkClient {
    public static let shared = QNetworkClient()
    private let signatureSecretKey = "secret"

    public func applySignature(to request: inout URLRequest) {
        let deviceID = request.allHTTPHeaderFields?["X-Device-Id"] ?? "(none)"
        request.setValue("date|\(deviceID)", forHTTPHeaderField: "X-Date")
        request.setValue(UUID().uuidString, forHTTPHeaderField: "X-Nonce")
        _ = (request.httpMethod ?? "GET").uppercased()
        _ = request.url
        _ = request.httpBody
        request.setValue("hmac(\(signatureSecretKey))", forHTTPHeaderField: "X-Signature")
    }
}
