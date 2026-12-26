import AppKit

// Draw one vector mark at every scale to keep the bundle small.
let dir = URL(fileURLWithPath:CommandLine.arguments[1])
for scale in [1,2] {
    for size in [16,32,128,256] {
        let w = size*scale
        let rep = NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:w,pixelsHigh:w,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
        let context = NSGraphicsContext(bitmapImageRep:rep)!
        NSGraphicsContext.current = context
        let k = CGFloat(w)/100
        context.cgContext.scaleBy(x:k,y:k)
        let bg = NSBezierPath(roundedRect:NSRect(x:6,y:6,width:88,height:88),xRadius:15,yRadius:15)
        NSColor(srgbRed:0.065,green:0.065,blue:0.065,alpha:1).setFill()
        bg.fill()
        NSColor(srgbRed:0.86,green:0.74,blue:0.52,alpha:1).setStroke()
        // An interlocking ER monogram with a separate baseline.
        let lines: [[NSPoint]] = [
            [.init(x:17,y:77),.init(x:49,y:77),.init(x:49,y:68)],
            [.init(x:17,y:28),.init(x:49,y:28),.init(x:49,y:37)],
            [.init(x:23,y:77),.init(x:23,y:28)],
            [.init(x:23,y:52),.init(x:42,y:52)],
            [.init(x:42,y:59),.init(x:42,y:46)],
            [.init(x:55,y:28),.init(x:55,y:66),.init(x:62,y:66)],
            [.init(x:49,y:28),.init(x:62,y:28)],
            [.init(x:55,y:45),.init(x:63,y:45),.init(x:78,y:28),.init(x:83,y:28)],
            [.init(x:17,y:19),.init(x:83,y:19)]
        ]
        let mark=NSBezierPath()
        for points in lines {
            mark.move(to:points[0])
            for point in points.dropFirst() { mark.line(to:point) }
        }
        mark.move(to:.init(x:62,y:66))
        mark.curve(to:.init(x:63,y:45),controlPoint1:.init(x:85,y:66),controlPoint2:.init(x:85,y:45))
        mark.lineWidth = w < 64 ? 4 : 2.7
        mark.stroke()
        let n = "icon_\(size)x\(size)" + (scale==2 ? "@2x" : "") + ".png"
        try rep.representation(using:.png,properties:[:])!.write(to:dir.appendingPathComponent(n))
    }
}

// Package PNG representations directly to support headless builds.
func length(_ n:Int) -> Data {
    var big = UInt32(n).bigEndian
    return Data(bytes:&big,count:4)
}
var body = Data()
for (key,file) in [("icp4","16x16"),("icp5","32x32"),("icp6","32x32@2x"),("ic07","128x128"),("ic08","256x256"),("ic09","256x256@2x")] {
    let png = try Data(contentsOf:dir.appendingPathComponent("icon_"+file+".png"))
    body += Data(key.utf8) + length(png.count+8) + png
}
try (Data("icns".utf8)+length(body.count+8)+body).write(to:dir.appendingPathComponent("Room.icns"))
