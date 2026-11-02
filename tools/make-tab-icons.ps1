Add-Type -AssemblyName System.Drawing
$assetDir = Join-Path $PSScriptRoot '..\miniprogram\assets'
New-Item -ItemType Directory -Path $assetDir -Force | Out-Null
foreach ($name in @('home', 'orders', 'messages', 'me')) {
  foreach ($active in @($false, $true)) {
    $bitmap = [System.Drawing.Bitmap]::new(81, 81)
    $graphics = [System.Drawing.Graphics]::FromImage($bitmap)
    $graphics.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $color = if ($active) { [System.Drawing.ColorTranslator]::FromHtml('#277A52') } else { [System.Drawing.ColorTranslator]::FromHtml('#78857D') }
    $pen = [System.Drawing.Pen]::new($color, 5)
    $pen.StartCap = [System.Drawing.Drawing2D.LineCap]::Round
    $pen.EndCap = [System.Drawing.Drawing2D.LineCap]::Round
    switch ($name) {
      'home' {
        $points = [System.Drawing.Point[]]@([System.Drawing.Point]::new(12, 38), [System.Drawing.Point]::new(40, 14), [System.Drawing.Point]::new(69, 38))
        $graphics.DrawLines($pen, $points)
        $graphics.DrawLine($pen, 20, 35, 20, 66)
        $graphics.DrawLine($pen, 61, 35, 61, 66)
        $graphics.DrawLine($pen, 20, 66, 61, 66)
        $graphics.DrawRectangle($pen, 35, 48, 12, 18)
      }
      'orders' {
        $graphics.DrawRectangle($pen, 20, 17, 43, 50)
        $graphics.DrawLine($pen, 30, 32, 53, 32)
        $graphics.DrawLine($pen, 30, 43, 53, 43)
        $graphics.DrawLine($pen, 30, 54, 47, 54)
      }
      'messages' {
        $graphics.DrawEllipse($pen, 14, 17, 53, 42)
        $graphics.DrawLine($pen, 25, 55, 22, 69)
        $graphics.DrawLine($pen, 22, 69, 40, 59)
        $graphics.DrawLine($pen, 27, 38, 54, 38)
      }
      'me' {
        $graphics.DrawEllipse($pen, 30, 12, 22, 22)
        $graphics.DrawArc($pen, 16, 42, 51, 33, 180, 180)
      }
    }
    $file = if ($active) { "$name-active.png" } else { "$name.png" }
    $bitmap.Save((Join-Path $assetDir $file), [System.Drawing.Imaging.ImageFormat]::Png)
    $pen.Dispose(); $graphics.Dispose(); $bitmap.Dispose()
  }
}
