import AppKit
let dir = URL(fileURLWithPath:CommandLine.arguments[1])
for points in [16,32,128,256,512] {
    for scale in 1...2 {
        let n=points*scale
        let bitmap=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:n,pixelsHigh:n,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
        NSGraphicsContext.saveGraphicsState()
        let graphics=NSGraphicsContext(bitmapImageRep:bitmap)!
        NSGraphicsContext.current=graphics
        graphics.cgContext.scaleBy(x:CGFloat(n)/1024,y:CGFloat(n)/1024)
        let tile=NSBezierPath(roundedRect:NSRect(x:98,y:98,width:828,height:828),xRadius:185,yRadius:185)
        let grad=NSGradient(starting:NSColor(srgbRed:0.025,green:0.63,blue:0.52,alpha:1),ending:NSColor(srgbRed:0.012,green:0.24,blue:0.32,alpha:1))!
        grad.draw(in:tile,angle:-64)
        NSColor.white.setStroke()
        let p=NSBezierPath()
        p.lineWidth=64; p.lineCapStyle = .round; p.lineJoinStyle = .round
        p.move(to:NSPoint(x:512,y:754));p.line(to:NSPoint(x:512,y:398))
        p.move(to:NSPoint(x:358,y:545));p.line(to:NSPoint(x:512,y:391));p.line(to:NSPoint(x:666,y:545))
        p.move(to:NSPoint(x:303,y:271));p.line(to:NSPoint(x:721,y:271))
        p.stroke()
        NSGraphicsContext.restoreGraphicsState()
        let name="icon_\(points)x\(points)"+(scale==2 ? "@2x":"")+".png"
        try bitmap.representation(using:.png,properties:[:])!.write(to:dir.appendingPathComponent(name))
    }
}
