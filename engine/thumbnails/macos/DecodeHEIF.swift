import Foundation
import ImageIO
import UniformTypeIdentifiers

enum DecodeError: Error, CustomStringConvertible {
    case invalidInput, invalidSize, failedEncode

    var description: String {
        switch self {
        case .invalidInput: "ImageIO could not open or decode this HEIC/HEIF image"
        case .invalidSize: "ImageIO could not determine a supported image size"
        case .failedEncode: "ImageIO could not encode the decoded pixels"
        }
    }
}

func decode(_ path: String, maxSide: Int?) throws -> Data {
    let url = URL(fileURLWithPath: path)
    let createOptions = [kCGImageSourceShouldCache: false] as CFDictionary
    guard let source = CGImageSourceCreateWithURL(url as CFURL, createOptions),
          let props = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any] else {
        throw DecodeError.invalidInput
    }
    guard let width = props[kCGImagePropertyPixelWidth] as? Int,
          let height = props[kCGImagePropertyPixelHeight] as? Int,
          width > 0, height > 0, width <= 100_000_000 / height else {
        throw DecodeError.invalidSize
    }
    let options = [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceCreateThumbnailWithTransform: true,
        kCGImageSourceThumbnailMaxPixelSize: maxSide.map { min($0, max(width, height)) } ?? max(width, height)
    ] as CFDictionary
    guard let image = CGImageSourceCreateThumbnailAtIndex(source, 0, options) else {
        throw DecodeError.invalidInput
    }
    let output = NSMutableData()
    guard let dest = CGImageDestinationCreateWithData(output, UTType.png.identifier as CFString, 1, nil) else {
        throw DecodeError.failedEncode
    }
    CGImageDestinationAddImage(dest, image, nil)
    guard CGImageDestinationFinalize(dest) else { throw DecodeError.failedEncode }
    return output as Data
}

do {
    let args = CommandLine.arguments
    guard args.count == 3 else { throw DecodeError.invalidInput }
    let data = try decode(args[1], maxSide: Int(args[2]))
    try FileHandle.standardOutput.write(contentsOf: data)
} catch {
    FileHandle.standardError.write(Data("\(error)\n".utf8))
    exit(1)
}
