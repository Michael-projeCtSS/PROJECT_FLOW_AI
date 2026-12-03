// ProjectFlow AI — shared look of the Windows installer, maintenance tool and launcher (Product Experience Rebuild,
// gate 1). Author: Michał Gomółka. Plain WinForms, C# 5 syntax (compiled together with Setup.cs and Launcher.cs).
//
// Why hand-made layout: the windows are laid out in logical pixels (96 DPI) converted with the system DPI, and every
// wrapped text is measured with the renderer that draws it, so no text is clipped at 100–200 % scaling, with Polish
// letters or with long paths (a path is broken at its separators, never cut off).
// PROJECTFLOW_UI_SCALE=125|150|200 enlarges the interface on top of the system scaling (larger interface on request; also
// used to check the layout at higher scaling on a 100 % screen — the same code path, see docs/INSTALL.md).
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;

namespace ProjectFlow.Ui
{
    public static class Look
    {
        [DllImport("user32.dll")] private static extern bool SetProcessDPIAware();

        // the palette of the web application (tokens.css), so the installer, the launcher and the application look like one product
        public static readonly Color Text = Rgb(0x121A2A), Text2 = Rgb(0x4A5568), Text3 = Rgb(0x636F82), Border = Rgb(0xE5E9F0),
            BorderStrong = Rgb(0xD3D9E3), Canvas = Rgb(0xF5F7FA), Surface = Color.White, Accent = Rgb(0x4263EB), AccentHover = Rgb(0x3454D2),
            AccentSoft = Rgb(0xEEF2FF), AccentText = Rgb(0x3049C8), Ok = Rgb(0x0F7B5F), OkBg = Rgb(0xE7F6F1), Warn = Rgb(0x94600A),
            WarnBg = Rgb(0xFDF3E1), Danger = Rgb(0xB93A32), DangerBg = Rgb(0xFCEDEB), Navy = Rgb(0x182B46);

        public static float Factor = 1f;      // device pixels per logical pixel: system DPI / 96 × requested enlargement
        public static float Enlarge = 1f;     // PROJECTFLOW_UI_SCALE only (fonts in points already follow the system DPI)
        private static readonly Dictionary<string, Font> fonts = new Dictionary<string, Font>();

        public static Color Rgb(int rgb) { return Color.FromArgb((rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF); }

        // Before the first window: system-DPI aware (crisp text instead of a stretched bitmap), GDI text rendering.
        public static void Init()
        {
            try { SetProcessDPIAware(); } catch (EntryPointNotFoundException) { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            string requested = Environment.GetEnvironmentVariable("PROJECTFLOW_UI_SCALE");
            int percent;
            if (requested != null && int.TryParse(requested.Trim().TrimEnd('%'), out percent) && percent >= 100 && percent <= 300) Enlarge = percent / 100f;
            Factor = Enlarge;
            try { using (Graphics g = Graphics.FromHwnd(IntPtr.Zero)) Factor = g.DpiX / 96f * Enlarge; }
            catch (Exception) { }  // no screen (a service session): silent operations only
        }

        public static int Px(float logical) { return (int)Math.Round(logical * Factor); }

        public static Font Font(float points) { return Get("Segoe UI", points, FontStyle.Regular); }
        public static Font Strong(float points) { return Get("Segoe UI Semibold", points, FontStyle.Regular); }
        public static Font Mono(float points) { return Get("Consolas", points, FontStyle.Regular); }

        private static Font Get(string family, float points, FontStyle style)
        {
            string key = family + "|" + points;
            Font f;
            if (!fonts.TryGetValue(key, out f)) { f = new Font(family, points * Enlarge, style); fonts[key] = f; }
            return f;
        }

        private const TextFormatFlags Wrap = TextFormatFlags.WordBreak | TextFormatFlags.TextBoxControl | TextFormatFlags.NoPrefix;

        // The text with every token wider than the line broken at path separators (or anywhere, as a last resort).
        public static string Fit(string text, Font font, int width)
        {
            StringBuilder sb = new StringBuilder();
            string[] lines = (text ?? "").Replace("\r", "").Split('\n');
            for (int li = 0; li < lines.Length; li++)
            {
                if (li > 0) sb.Append('\n');
                string[] words = lines[li].Split(' ');
                for (int wi = 0; wi < words.Length; wi++)
                {
                    if (wi > 0) sb.Append(' ');
                    sb.Append(Measure(words[wi], font) <= width ? words[wi] : Break(words[wi], font, width));
                }
            }
            return sb.ToString();
        }

        public static int Measure(string s, Font font)
        {
            return TextRenderer.MeasureText(s, font, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.NoPrefix | TextFormatFlags.SingleLine).Width;
        }

        private static string Break(string word, Font font, int width)
        {
            List<string> parts = new List<string>();
            int start = 0;
            for (int i = 0; i < word.Length; i++)
                if (word[i] == '\\' || word[i] == '/' || i == word.Length - 1) { parts.Add(word.Substring(start, i - start + 1)); start = i + 1; }
            StringBuilder result = new StringBuilder(), line = new StringBuilder();
            foreach (string part in parts)
            {
                if (line.Length > 0 && Measure(line + part, font) > width) { result.Append(line).Append('\n'); line.Length = 0; }
                if (Measure(part, font) > width)
                {   // a single segment longer than the line: by characters
                    foreach (char c in part)
                    {
                        if (line.Length > 0 && Measure(line.ToString() + c, font) > width) { result.Append(line).Append('\n'); line.Length = 0; }
                        line.Append(c);
                    }
                }
                else line.Append(part);
            }
            return result.Append(line).ToString();
        }

        public static int LineHeight(Font font)
        {
            return TextRenderer.MeasureText("ĄgŻ", font, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.NoPrefix).Height;
        }

        public static int TextHeight(string fitted, Font font, int width)
        {
            return TextRenderer.MeasureText(fitted, font, new Size(width, int.MaxValue), Wrap).Height;
        }

        public static Label Label(string text, Font font, Color color)
        {
            Label l = new Label();
            l.Text = text; l.Font = font; l.ForeColor = color; l.AutoSize = false; l.UseMnemonic = false; l.BackColor = Color.Transparent;
            return l;
        }

        public static Button Button(string text, bool primary)
        {
            Button b = new Button();
            b.Text = text; b.Font = primary ? Strong(9.5f) : Font(9.5f); b.FlatStyle = FlatStyle.Flat; b.UseMnemonic = false;
            b.FlatAppearance.BorderSize = 1; b.Cursor = Cursors.Hand; b.UseVisualStyleBackColor = false;
            Paint(b, primary);
            b.EnabledChanged += delegate { Paint(b, primary); };
            return b;
        }

        // a flat button keeps its colours when disabled: grey it explicitly, so a disabled main button never looks clickable
        private static void Paint(Button b, bool primary)
        {
            if (!b.Enabled)
            {
                b.BackColor = Canvas; b.ForeColor = Text3; b.FlatAppearance.BorderColor = Border;
                b.FlatAppearance.MouseOverBackColor = Canvas; b.FlatAppearance.MouseDownBackColor = Canvas;
                return;
            }
            b.BackColor = primary ? Accent : Surface; b.ForeColor = primary ? Color.White : Text;
            b.FlatAppearance.BorderColor = primary ? Accent : BorderStrong;
            b.FlatAppearance.MouseOverBackColor = primary ? AccentHover : Canvas;
            b.FlatAppearance.MouseDownBackColor = primary ? AccentHover : Border;
        }

        public static int ButtonWidth(Button b, int minLogical)
        {
            return Math.Max(Px(minLogical), Measure(b.Text, b.Font) + Px(32));
        }

        public static LinkLabel Link(string text)
        {
            LinkLabel l = new LinkLabel();
            l.Text = text; l.Font = Font(9.5f); l.AutoSize = true; l.LinkColor = AccentText; l.ActiveLinkColor = AccentHover; l.VisitedLinkColor = AccentText;
            l.LinkBehavior = LinkBehavior.HoverUnderline; l.UseMnemonic = false; l.BackColor = Color.Transparent;
            return l;
        }

        public static Control Rule(Color color)
        {
            Panel p = new Panel(); p.BackColor = color; p.Height = Math.Max(1, Px(1));
            return p;
        }

        public static Rectangle Working(Control c)
        {
            return Screen.FromControl(c).WorkingArea;
        }
    }

    // Lays controls out from top to bottom inside a host, at the full width of a column (logical sizes, device pixels inside).
    public sealed class Column
    {
        private readonly Control host;
        private readonly int left;
        public readonly int Width;
        public int Y;
        public int Left { get { return left; } }

        public Column(Control host, float leftLogical, float topLogical, int widthPx)
        {
            this.host = host; left = Look.Px(leftLogical); Y = Look.Px(topLogical); Width = widthPx;
        }

        public Label Text(string text, Font font, Color color, float gapAfter)
        {
            return TextAt(text, font, color, 0, Width, gapAfter);
        }

        public Label TextAt(string text, Font font, Color color, int indentPx, int widthPx, float gapAfter)
        {
            string fitted = Look.Fit(text, font, widthPx);
            int h = Look.TextHeight(fitted, font, widthPx) + Look.Px(2);
            Label l = Look.Label(fitted, font, color);
            l.SetBounds(left + indentPx, Y, widthPx, h);
            host.Controls.Add(l);
            Y += h + Look.Px(gapAfter);
            return l;
        }

        // a short statement with a small round bullet in front of it
        public Label Bullet(string text, Color bullet, float gapAfter)
        {
            Font f = Look.Font(9.5f);
            int indent = Look.Px(18), dot = Math.Max(4, Look.Px(6));
            Label mark = new Label();
            mark.BackColor = Color.Transparent;
            int lineHeight = TextRenderer.MeasureText("Ag", f, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.NoPrefix).Height;
            mark.SetBounds(left + Look.Px(3), Y + (lineHeight - dot) / 2 + Look.Px(1), dot + 2, dot + 2);
            mark.Paint += delegate(object s, PaintEventArgs e)
            {
                e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
                using (SolidBrush b = new SolidBrush(bullet)) e.Graphics.FillEllipse(b, 0, 0, dot, dot);
            };
            host.Controls.Add(mark);
            return TextAt(text, f, Look.Text2, indent, Width - indent, gapAfter);
        }

        public T Add<T>(T c, float heightLogical, float gapAfter) where T : Control
        {
            return AddPx(c, Look.Px(heightLogical), gapAfter);
        }

        public T AddPx<T>(T c, int heightPx, float gapAfter) where T : Control
        {
            c.SetBounds(left, Y, Width, heightPx);
            host.Controls.Add(c);
            Y += heightPx + Look.Px(gapAfter);
            return c;
        }

        // a framed note (information or warning) with wrapped text inside
        public Panel Note(string text, Color background, Color edge, Color ink, float gapAfter)
        {
            Font f = Look.Font(9f);
            int pad = Look.Px(12), inner = Width - 2 * pad;
            string fitted = Look.Fit(text, f, inner);
            int h = Look.TextHeight(fitted, f, inner) + Look.Px(2);
            Panel box = new Panel();
            box.BackColor = background;
            box.SetBounds(left, Y, Width, h + 2 * pad - Look.Px(2));
            box.Paint += delegate(object s, PaintEventArgs e)
            {
                using (Pen p = new Pen(edge)) e.Graphics.DrawRectangle(p, 0, 0, box.Width - 1, box.Height - 1);
            };
            Label l = Look.Label(fitted, f, ink);
            l.SetBounds(pad, pad - Look.Px(1), inner, h);
            box.Controls.Add(l);
            host.Controls.Add(box);
            Y += box.Height + Look.Px(gapAfter);
            return box;
        }

        public void Gap(float logical) { Y += Look.Px(logical); }

        // the stages of a running operation (installation, uninstallation), one row each
        public StageList Stages(string[] names) { return new StageList(this, host, names); }
    }

    // A row per stage: a numbered badge, the stage name and its state word (oczekuje / w toku / gotowe / nie dotyczy / przerwano).
    public sealed class StageList
    {
        private readonly Badge[] badges;
        private readonly Label[] words;

        internal StageList(Column c, Control host, string[] names)
        {
            Font f = Look.Font(9.5f);
            int lh = Look.LineHeight(f), d = Look.Px(20), stateW = 0;
            foreach (string w in new[] { "oczekuje", "w toku", "gotowe", "nie dotyczy", "przerwano" }) stateW = Math.Max(stateW, Look.Measure(w, f));
            stateW += Look.Px(6);
            badges = new Badge[names.Length]; words = new Label[names.Length];
            for (int i = 0; i < names.Length; i++)
            {
                int nameW = c.Width - d - Look.Px(12) - stateW - Look.Px(10);
                string fitted = Look.Fit(names[i], f, nameW);
                int nh = Look.TextHeight(fitted, f, nameW), rowH = Math.Max(d, nh) + Look.Px(12);
                badges[i] = new Badge(Mark.Pending, (i + 1).ToString());
                badges[i].SetBounds(c.Left, c.Y + (rowH - d) / 2, d + 1, d + 1);
                Label name = Look.Label(fitted, f, Look.Text2);
                name.SetBounds(c.Left + d + Look.Px(12), c.Y + (rowH - nh) / 2, nameW, nh + Look.Px(2));
                words[i] = Look.Label("oczekuje", f, Look.Text3);
                words[i].TextAlign = ContentAlignment.MiddleRight;
                words[i].SetBounds(c.Left + c.Width - stateW, c.Y + (rowH - lh) / 2, stateW, lh + Look.Px(2));
                host.Controls.Add(badges[i]); host.Controls.Add(name); host.Controls.Add(words[i]);
                c.Y += rowH;
            }
        }

        public int Count { get { return badges.Length; } }

        public void Set(int i, Mark m)
        {
            if (badges[i].State == m) return;
            badges[i].State = m;
            words[i].Text = m == Mark.Done ? "gotowe" : m == Mark.Skipped ? "nie dotyczy" : m == Mark.Running ? "w toku" : m == Mark.Failed ? "przerwano" : "oczekuje";
            words[i].ForeColor = m == Mark.Done ? Look.Ok : m == Mark.Running ? Look.AccentText : m == Mark.Failed ? Look.Danger : Look.Text3;
        }
    }

    // The common frame of the installer, the maintenance tool and the launcher: a header with the product name, an optional
    // band (the wizard's steps), a scrolling body and a footer with links on the left and buttons on the right.
    public class ShellForm : Form
    {
        protected readonly Panel Head = new Panel(), Body = new Panel(), Foot = new Panel();
        private Control band;
        private Label title, subtitle;

        protected void Shell(string caption, string heading, string sub, Control bandControl, int widthLogical, int heightLogical)
        {
            Text = caption; Font = Look.Font(9.5f); BackColor = Look.Surface; AutoScaleMode = AutoScaleMode.None;
            FormBorderStyle = FormBorderStyle.FixedSingle; MaximizeBox = false; StartPosition = FormStartPosition.CenterScreen;
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (Exception) { }
            band = bandControl;
            PictureBox logo = new PictureBox();
            logo.SizeMode = PictureBoxSizeMode.Zoom; logo.BackColor = Color.Transparent;
            try { if (Icon != null) logo.Image = new Icon(Icon, 48, 48).ToBitmap(); } catch (Exception) { }
            title = Look.Label(heading, Look.Strong(13f), Look.Text);
            subtitle = Look.Label(sub, Look.Font(9f), Look.Text3);
            int th = Look.LineHeight(title.Font), sh = Look.LineHeight(subtitle.Font), headH = Math.Max(Look.Px(66), th + sh + Look.Px(24));
            Head.BackColor = Look.Surface;
            Head.Height = headH;
            logo.SetBounds(Look.Px(28), (headH - Look.Px(36)) / 2, Look.Px(36), Look.Px(36));
            title.SetBounds(Look.Px(76), (headH - th - sh) / 2 - Look.Px(1), Look.Px(520), th);
            subtitle.SetBounds(Look.Px(77), (headH - th - sh) / 2 + th, Look.Px(520), sh);
            Head.Controls.AddRange(new Control[] { logo, title, subtitle });
            Head.Paint += delegate(object s, PaintEventArgs e) { using (Pen p = new Pen(Look.Border)) e.Graphics.DrawLine(p, 0, Head.Height - 1, Head.Width, Head.Height - 1); };
            Body.BackColor = Look.Surface; Body.AutoScroll = true;
            Foot.BackColor = Look.Canvas; Foot.Height = Look.Px(60);
            Foot.Paint += delegate(object s, PaintEventArgs e) { using (Pen p = new Pen(Look.Border)) e.Graphics.DrawLine(p, 0, 0, Foot.Width, 0); };
            Controls.Add(Head);
            if (band != null) Controls.Add(band);
            Controls.Add(Body); Controls.Add(Foot);
            Fit(widthLogical, heightLogical);
        }

        protected void SetSubtitle(string text) { subtitle.Text = text; }

        // client size in logical pixels, never larger than the screen's working area (the body scrolls instead)
        protected void Fit(int widthLogical, int heightLogical)
        {
            FitPx(Look.Px(widthLogical), Look.Px(heightLogical));
        }

        protected void FitPx(int w, int h)
        {
            Rectangle area = Screen.FromPoint(Cursor.Position).WorkingArea;
            ClientSize = new Size(Math.Min(w, area.Width - Look.Px(16)), Math.Min(h, area.Height - SystemInformation.CaptionHeight - Look.Px(16)));
            Arrange();
        }

        protected int ChromeHeight { get { return Head.Height + (band != null ? band.Height : 0) + Foot.Height; } }

        private void Arrange()
        {
            int w = ClientSize.Width, h = ClientSize.Height, y = 0;
            Head.SetBounds(0, 0, w, Head.Height); y += Head.Height;
            if (band != null) { band.SetBounds(0, y, w, band.Height); y += band.Height; }
            Body.SetBounds(0, y, w, h - y - Foot.Height);
            Foot.SetBounds(0, h - Foot.Height, w, Foot.Height);
        }

        protected Column NewPage()
        {
            Body.SuspendLayout();
            Body.AutoScrollPosition = new Point(0, 0);
            while (Body.Controls.Count > 0) { Control c = Body.Controls[0]; Body.Controls.RemoveAt(0); c.Dispose(); }
            return new Column(Body, 32, 22, Body.ClientSize.Width - Look.Px(64));
        }

        protected void EndPage(Column c)
        {
            Label end = new Label();
            end.SetBounds(0, c.Y, 1, Look.Px(14));
            Body.Controls.Add(end);
            Body.ResumeLayout();
        }

        // buttons from left to right, laid out from the right edge; links from the left edge
        protected void SetFooter(Control[] links, params Button[] buttons)
        {
            while (Foot.Controls.Count > 0) Foot.Controls.RemoveAt(0);
            int h = Look.Px(32), y = (Foot.Height - h) / 2, x = Foot.Width - Look.Px(24);
            for (int i = buttons.Length - 1; i >= 0; i--)
            {
                int w = Look.ButtonWidth(buttons[i], 96);
                x -= w;
                buttons[i].SetBounds(x, y, w, h);
                Foot.Controls.Add(buttons[i]);
                x -= Look.Px(8);
            }
            int lx = Look.Px(28);
            if (links != null)
                foreach (Control l in links)
                {
                    Size s = l.GetPreferredSize(Size.Empty);
                    l.SetBounds(lx, (Foot.Height - s.Height) / 2, s.Width, s.Height);
                    Foot.Controls.Add(l);
                    lx += s.Width + Look.Px(18);
                }
        }
    }

    public enum Mark { Pending, Running, Done, Skipped, Failed }

    // Step indicator of a wizard: numbered circles, finished steps with a tick, the current one highlighted.
    public sealed class StepBar : Control
    {
        private readonly string[] steps;
        private int current;

        public StepBar(string[] steps)
        {
            this.steps = steps;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            BackColor = Look.Surface;
        }

        public int Current { get { return current; } set { current = value; Invalidate(); } }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.Clear(BackColor);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            int d = Look.Px(22), x = Look.Px(32), cy = Height / 2;
            for (int i = 0; i < steps.Length; i++)
            {
                Mark m = i < current ? Mark.Done : i == current ? Mark.Running : Mark.Pending;
                Badge.Draw(g, new Rectangle(x, cy - d / 2, d, d), m, (i + 1).ToString());
                Font f = i == current ? Look.Strong(9.5f) : Look.Font(9.5f);
                Size s = TextRenderer.MeasureText(g, steps[i], f, new Size(int.MaxValue, int.MaxValue), TextFormatFlags.NoPrefix | TextFormatFlags.NoPadding);
                TextRenderer.DrawText(g, steps[i], f, new Point(x + d + Look.Px(8), cy - s.Height / 2), i == current ? Look.Text : i < current ? Look.Text2 : Look.Text3,
                                      TextFormatFlags.NoPrefix | TextFormatFlags.NoPadding);
                x += d + Look.Px(8) + s.Width + Look.Px(14);
                if (i < steps.Length - 1)
                {
                    using (Pen p = new Pen(i < current ? Look.Ok : Look.BorderStrong, Math.Max(1f, Look.Factor))) g.DrawLine(p, x, cy, x + Look.Px(22), cy);
                    x += Look.Px(22) + Look.Px(14);
                }
            }
            using (Pen p = new Pen(Look.Border)) g.DrawLine(p, 0, Height - 1, Width, Height - 1);
        }
    }

    // A round state mark: not only a colour — a tick, a dash, an exclamation mark or a number tell the state apart.
    public sealed class Badge : Control
    {
        private Mark mark;
        private readonly string label;

        public Badge(Mark mark, string label)
        {
            this.mark = mark; this.label = label;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint | ControlStyles.SupportsTransparentBackColor, true);
            BackColor = Color.Transparent;
        }

        public Mark State { get { return mark; } set { mark = value; Invalidate(); } }

        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            int d = Math.Min(Width, Height) - 1;
            Draw(e.Graphics, new Rectangle(0, (Height - d) / 2, d, d), mark, label);
        }

        public static void Draw(Graphics g, Rectangle c, Mark m, string label)
        {
            Color fill = m == Mark.Done ? Look.Ok : m == Mark.Running ? Look.Accent : m == Mark.Failed ? Look.Danger : Look.Surface;
            Color edge = m == Mark.Pending || m == Mark.Skipped ? Look.BorderStrong : fill;
            using (SolidBrush b = new SolidBrush(fill)) g.FillEllipse(b, c);
            using (Pen p = new Pen(edge, Math.Max(1f, Look.Factor))) g.DrawEllipse(p, c);
            float w = Math.Max(1.5f, 2f * Look.Factor);
            if (m == Mark.Done)
                using (Pen p = new Pen(Color.White, w))
                {
                    p.StartCap = LineCap.Round; p.EndCap = LineCap.Round; p.LineJoin = LineJoin.Round;
                    g.DrawLines(p, new[] { new PointF(c.Left + c.Width * .28f, c.Top + c.Height * .52f), new PointF(c.Left + c.Width * .44f, c.Top + c.Height * .68f),
                                           new PointF(c.Left + c.Width * .73f, c.Top + c.Height * .36f) });
                }
            else if (m == Mark.Skipped)
                using (Pen p = new Pen(Look.Text3, w)) g.DrawLine(p, c.Left + c.Width * .32f, c.Top + c.Height * .5f, c.Left + c.Width * .68f, c.Top + c.Height * .5f);
            else if (m == Mark.Failed)
                TextRenderer.DrawText(g, "!", Look.Strong(9f), c, Color.White, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding);
            else if (!string.IsNullOrEmpty(label))
                TextRenderer.DrawText(g, label, Look.Strong(8.5f), c, m == Mark.Running ? Color.White : Look.Text3,
                                      TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.NoPadding);
            else if (m == Mark.Running)
                using (SolidBrush b = new SolidBrush(Color.White)) g.FillEllipse(b, c.Left + c.Width * .35f, c.Top + c.Height * .35f, c.Width * .3f, c.Height * .3f);
        }
    }
}
