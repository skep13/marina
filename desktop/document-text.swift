import AppKit
import Foundation
import PDFKit

enum DocumentError: String, Error {
    case unsupported = "This document format is unsupported."
    case unreadable = "No readable text was found. The document may be scanned or protected."
    case tooLong = "The document contains more than 96 KB of text."
}

func extract(_ data: Data, format: String) throws -> String {
    switch format {
    case "pdf":
        guard let pdf = PDFDocument(data: data), !pdf.isLocked else {
            throw DocumentError.unreadable
        }
        var pages: [String] = []
        var count = 0
        for index in 0..<pdf.pageCount {
            guard let text = pdf.page(at: index)?.string else { continue }
            count += text.utf8.count + 2
            guard count <= 96_000 else { throw DocumentError.tooLong }
            pages.append(text)
        }
        return pages.joined(separator: "\n\n")
    case "docx", "rtf":
        let kind: NSAttributedString.DocumentType = format == "docx" ? .officeOpenXML : .rtf
        let text = try NSAttributedString(data: data, options: [.documentType: kind], documentAttributes: nil)
        return text.string
    default:
        throw DocumentError.unsupported
    }
}

do {
    guard let format = CommandLine.arguments.dropFirst().first else {
        throw DocumentError.unsupported
    }
    let data = FileHandle.standardInput.readDataToEndOfFile()
    let text = try extract(data, format: format)
    guard !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
        throw DocumentError.unreadable
    }
    guard text.utf8.count <= 96_000 else { throw DocumentError.tooLong }
    FileHandle.standardOutput.write(Data(text.utf8))
} catch {
    let message = (error as? DocumentError)?.rawValue ?? DocumentError.unreadable.rawValue
    FileHandle.standardError.write(Data(message.utf8))
    exit(1)
}
