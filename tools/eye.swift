// 그림과 PDF를 이 맥 안에서만 살핀다: 글자 인식, 얼굴 찾기, 가리기
import AppKit
import Foundation
import ImageIO
import PDFKit
import UniformTypeIdentifiers
import Vision

func die(_ s: String) -> Never { FileHandle.standardError.write((s + "\n").data(using: .utf8)!); exit(1) }

/// 사진 방향을 바로잡아 읽는다. 움직이는 그림은 다루지 않는다.
func load(_ p: String) -> CGImage {
  guard let s = CGImageSourceCreateWithURL(URL(fileURLWithPath: p) as CFURL, nil), CGImageSourceGetCount(s) == 1,
        let d = CGImageSourceCopyPropertiesAtIndex(s, 0, nil) as? [CFString: Any],
        let w = d[kCGImagePropertyPixelWidth] as? Int, let h = d[kCGImagePropertyPixelHeight] as? Int,
        let i = CGImageSourceCreateThumbnailAtIndex(s, 0, [
          kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true,
          kCGImageSourceThumbnailMaxPixelSize: max(w, h)] as CFDictionary)
  else { die("그림을 읽지 못함") }
  return i
}

func save(_ i: CGImage, _ p: String) {
  let t: UTType = p.lowercased().hasSuffix("png") ? .png : .jpeg
  guard let d = CGImageDestinationCreateWithURL(URL(fileURLWithPath: p) as CFURL, t.identifier as CFString, 1, nil) else { die("그림을 쓰지 못함") }
  CGImageDestinationAddImage(d, i, [kCGImageDestinationLossyCompressionQuality: 0.88] as CFDictionary)
  if !CGImageDestinationFinalize(d) { die("그림을 쓰지 못함") }
}

func canvas(_ w: Int, _ h: Int) -> CGContext {
  guard let c = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8, bytesPerRow: 0,
                          space: CGColorSpace(name: CGColorSpace.sRGB)!, bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)
  else { die("그림판을 만들지 못함") }
  return c
}

func arr(_ r: CGRect) -> [Double] { [r.minX, r.minY, r.width, r.height].map { Double($0) } }

func scan(_ p: String) throws -> [String: Any] {
  let img = load(p)
  if img.width < 40 || img.height < 24 { return ["lines": [], "faces": [], "people": 0] }
  let t = VNRecognizeTextRequest()
  t.recognitionLevel = .accurate
  t.recognitionLanguages = ["ko-KR", "en-US"]
  t.usesLanguageCorrection = false
  let f = VNDetectFaceRectanglesRequest(), h = VNDetectHumanRectanglesRequest()
  try VNImageRequestHandler(cgImage: img, options: [:]).perform([t, f, h])
  let lines: [[String: Any]] = (t.results ?? []).compactMap { o in
    guard let c = o.topCandidates(1).first else { return nil }
    let s = c.string
    var cs: [[Double]] = [], i = s.startIndex
    while i < s.endIndex {
      let n = s.index(after: i)
      let b = arr(((try? c.boundingBox(for: i..<n)) ?? nil)?.boundingBox ?? o.boundingBox)
      for _ in s[i..<n].unicodeScalars { cs.append(b) }  // 파이썬의 글자 수와 맞춘다
      i = n
    }
    return ["t": s, "c": cs]
  }
  return ["lines": lines, "faces": (f.results ?? []).map { arr($0.boundingBox) }, "people": (h.results ?? []).count]
}

func pdf(_ p: String) -> PDFDocument {
  guard let d = PDFDocument(url: URL(fileURLWithPath: p)), !d.isLocked else { die("PDF가 깨졌거나 잠겨 있음") }
  return d
}

let a = CommandLine.arguments
guard a.count > 2 else { die("사용법: eye 명령 파일") }
switch a[1] {
case "scan":
  print(String(data: try JSONSerialization.data(withJSONObject: try scan(a[2])), encoding: .utf8)!)

case "redact":  // 입력 출력 가릴자리
  let i = load(a[2]), c = canvas(i.width, i.height), W = CGFloat(i.width), H = CGFloat(i.height)
  c.draw(i, in: CGRect(x: 0, y: 0, width: W, height: H))
  c.setFillColor(CGColor(red: 0.45, green: 0.49, blue: 0.58, alpha: 1))
  for b in try JSONSerialization.jsonObject(with: a[4].data(using: .utf8)!) as! [[Double]] {
    c.fill(CGRect(x: CGFloat(b[0]) * W, y: CGFloat(b[1]) * H, width: CGFloat(b[2]) * W, height: CGFloat(b[3]) * H)
      .insetBy(dx: -W * 0.004, dy: -H * 0.004))
  }
  save(c.makeImage()!, a[3])

case "blank":
  let i = load(a[2]), c = canvas(i.width, i.height)
  c.setFillColor(CGColor(red: 0.93, green: 0.94, blue: 0.96, alpha: 1))
  c.fill(CGRect(x: 0, y: 0, width: i.width, height: i.height))
  save(c.makeImage()!, a[3])

case "pdftext":
  let d = pdf(a[2])
  print("\(d.pageCount)\n\(d.string ?? "")")

case "pdfpages":
  let d = pdf(a[2])
  for n in 0..<d.pageCount {
    let p = d.page(at: n)!, turn = p.rotation % 180 != 0, b = p.bounds(for: .cropBox)
    let w = turn ? b.height : b.width, h = turn ? b.width : b.height
    let c = canvas(Int(w * 2), Int(h * 2))
    c.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    c.fill(CGRect(x: 0, y: 0, width: w * 2, height: h * 2))
    c.scaleBy(x: 2, y: 2)
    p.draw(with: .cropBox, to: c)
    save(c.makeImage()!, a[3] + String(format: "/%04d.jpg", n))
  }

case "mkpdf":  // 출력 쪽그림...
  let d = PDFDocument()
  for (n, p) in a[3...].enumerated() {
    let i = load(p)
    guard let g = PDFPage(image: NSImage(cgImage: i, size: NSSize(width: i.width / 2, height: i.height / 2))) else { die("PDF를 만들지 못함") }
    d.insert(g, at: n)
  }
  if !d.write(to: URL(fileURLWithPath: a[2])) { die("PDF를 쓰지 못함") }

default: die("모르는 명령")
}
