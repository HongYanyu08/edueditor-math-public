Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type @"
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Threading;
public static class UI {
 [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
 [DllImport("user32.dll")] public static extern void SwitchToThisWindow(IntPtr hwnd,bool altTab);
 [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
 [DllImport("user32.dll")] public static extern bool IsZoomed(IntPtr hwnd);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)] public static extern int GetWindowText(IntPtr hwnd,System.Text.StringBuilder text,int capacity);
 [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hwnd, out int process);
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll",EntryPoint="PostMessageW")] public static extern bool Post(IntPtr h,uint m,IntPtr w,IntPtr l);
 [DllImport("user32.dll")] public static extern IntPtr GetKeyboardLayout(uint id);
 [DllImport("user32.dll",EntryPoint="SendMessageW",CharSet=CharSet.Unicode)] public static extern IntPtr SetTextMessage(IntPtr hwnd,uint msg,IntPtr w,string text);
 [DllImport("user32.dll")] public static extern void mouse_event(int flags,int dx,int dy,int data,IntPtr extra);
 [DllImport("user32.dll")] public static extern short VkKeyScanEx(char ch,IntPtr layout);
 [DllImport("user32.dll")] public static extern IntPtr LoadKeyboardLayout(string klid,uint flags);
 [DllImport("user32.dll")] public static extern uint SendInput(uint count,Input[] inputs,int size);
 [StructLayout(LayoutKind.Sequential)] public struct Keyboard { public ushort vk,scan; public uint flags,time; public IntPtr extra; }
 [StructLayout(LayoutKind.Explicit)] public struct Data { [FieldOffset(0)] public Keyboard key; [FieldOffset(0)] public Mouse mouse; }
 [StructLayout(LayoutKind.Sequential)] public struct Mouse { public int x,y,data,flags,time; public IntPtr extra; }
 [StructLayout(LayoutKind.Sequential)] public struct Input { public int type; public Data data; }
 static void Add(List<Input> inputs,int vk,int scan,uint flags) { inputs.Add(new Input { type=1, data=new Data { key=new Keyboard { vk=(ushort)vk,scan=(ushort)scan,flags=flags } } }); }
 static void Tap(List<Input> inputs,int vk,int scan,uint flags) {Add(inputs,vk,scan,flags);Add(inputs,vk,scan,flags|2);}
 static void Flush(List<Input> inputs) { if(inputs.Count!=0 && SendInput((uint)inputs.Count, inputs.ToArray(),Marshal.SizeOf(typeof(Input)))!=inputs.Count) throw new Exception("SendInput incomplete"); }
 public static void Key(int vk,int mod=0) { var inputs=new List<Input>(); Mods(inputs,mod,false); Tap(inputs,vk,0,0); Mods(inputs,mod,true); Flush(inputs); }
 static void Mods(List<Input> inputs,int mod,bool up) { uint f=up?2u:0u; if((mod&1)>0)Add(inputs,16,0,f);if((mod&2)>0)Add(inputs,17,0,f);if((mod&4)>0)Add(inputs,18,0,f); }
 public static void Text(string s) { var inputs=new List<Input>(); foreach(char ch in s) Tap(inputs,0,ch,4); Flush(inputs); }
 public static void Ascii(string s) { var inputs=new List<Input>(); var layout=LoadKeyboardLayout("00000409",0); foreach(char ch in s) { var pair=VkKeyScanEx(ch,layout); if(pair==-1)throw new Exception(ch.ToString()); var mod=pair>>8; Mods(inputs,mod,false);Tap(inputs,pair&255,0,0);Mods(inputs,mod,true); } Flush(inputs); }
 public static void Click(int x,int y,bool right=false) { SetCursorPos(x,y); Thread.Sleep(30); mouse_event(right?8:2,0,0,0,IntPtr.Zero); Thread.Sleep(25); mouse_event(right?16:4,0,0,0,IntPtr.Zero); }
 public static string Title(IntPtr hwnd) { var text=new System.Text.StringBuilder(1024); GetWindowText(hwnd,text,text.Capacity); return text.ToString(); }
}
"@
[void][UI]::SetProcessDPIAware()
$editors = @(Get-Process Editer -ErrorAction SilentlyContinue | Where-Object MainWindowHandle -ne 0)
if($editors.Count -ne 1){ throw 'Open one EduEditer window before running.' }
$ep = $editors[0]
$editorWindow = $ep.MainWindowHandle
function Confirm-EE {
  $processNumber=0
  [void][UI]::GetWindowThreadProcessId([UI]::GetForegroundWindow(), [ref]$processNumber)
  if($processNumber -ne $ep.Id){ throw 'EduEditer lost foreground; stop and inspect the document.' }
}
function Confirm-Document {
  if([UI]::GetForegroundWindow() -ne $editorWindow){ throw 'An unexpected window is active; stop and inspect.' }
  $title=[UI]::Title($editorWindow)
  if($title -cne $ExpectedTitle){ throw "Expected window title '$ExpectedTitle', found '$title'." }
}
function Focus-EE {
  if([UI]::Title($editorWindow) -cne $ExpectedTitle){ throw 'Select the intended EduEditer document first.' }
  if([UI]::GetForegroundWindow() -ne $editorWindow){
    [UI]::SwitchToThisWindow($editorWindow,$true)
    Start-Sleep -Milliseconds 260
  }
  Confirm-Document
}
function Save-AuditImage([string]$path) {
  $area=[Windows.Forms.Screen]::PrimaryScreen.WorkingArea
  $bitmap=[Drawing.Bitmap]::new($area.Width,$area.Height)
  $graphics=[Drawing.Graphics]::FromImage($bitmap)
  try {
    $graphics.CopyFromScreen($area.Location,[Drawing.Point]::Empty,$bitmap.Size,[Drawing.CopyPixelOperation]::SourceCopy)
    $bitmap.Save($path,[Drawing.Imaging.ImageFormat]::Png)
  }
  finally { $graphics.Dispose(); $bitmap.Dispose() }
}
