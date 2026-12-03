using System;
using System.Drawing;
using System.Windows.Forms;

namespace VirtuosoBridgeTool
{
    internal static class DpiScale
    {
        internal static float CurrentFactor()
        {
            try
            {
                using (Graphics g = Graphics.FromHwnd(IntPtr.Zero))
                {
                    return g.DpiX / 96f;
                }
            }
            catch
            {
                return 1f;
            }
        }

        internal static void Apply(Form form)
        {
            float factor = CurrentFactor();
            if (factor <= 1.001f)
            {
                return;
            }

            form.SuspendLayout();
            form.ClientSize = new Size(Scale(form.ClientSize.Width, factor), Scale(form.ClientSize.Height, factor));
            foreach (Control control in form.Controls)
            {
                ScaleTree(control, factor);
            }
            form.ResumeLayout(true);
            ClampToWorkingArea(form);
        }

        private static void ScaleTree(Control control, float factor)
        {
            control.SuspendLayout();
            Rectangle bounds = control.Bounds;
            control.Bounds = new Rectangle(
                Scale(bounds.X, factor), Scale(bounds.Y, factor),
                Scale(bounds.Width, factor), Scale(bounds.Height, factor));
            foreach (Control child in control.Controls)
            {
                ScaleTree(child, factor);
            }
            control.ResumeLayout(false);
        }

        private static void ClampToWorkingArea(Form form)
        {
            try
            {
                Rectangle work = Screen.FromControl(form).WorkingArea;
                int extraW = form.Width - form.ClientSize.Width;
                int extraH = form.Height - form.ClientSize.Height;
                int maxW = Math.Max(320, work.Width - extraW);
                int maxH = Math.Max(240, work.Height - extraH);

                if (form.ClientSize.Width > maxW || form.ClientSize.Height > maxH)
                {
                    form.AutoScroll = true;
                    form.ClientSize = new Size(
                        Math.Min(form.ClientSize.Width, maxW),
                        Math.Min(form.ClientSize.Height, maxH));
                    form.Location = new Point(
                        work.Left + (work.Width - form.Width) / 2,
                        work.Top + (work.Height - form.Height) / 2);
                }
            }
            catch { }
        }

        private static int Scale(int value, float factor)
        {
            return (int)Math.Round(value * factor, MidpointRounding.AwayFromZero);
        }
    }
}
