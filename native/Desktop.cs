using System;
using System.IO;
using System.Text;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

[assembly:System.Reflection.AssemblyVersion("1.3.1.0")]
[assembly:System.Reflection.AssemblyProduct("图影盒")]
[assembly:System.Reflection.AssemblyTitle("图影盒")]

sealed class Desktop : Form {
    const string Page="https://tuyingbox.local/index.html";
    readonly string root=AppDomain.CurrentDomain.BaseDirectory;
    readonly JavaScriptSerializer json=new JavaScriptSerializer { MaxJsonLength=64000000 };
    readonly WebView2 view=new WebView2{Dock=DockStyle.Fill,DefaultBackgroundColor=Color.FromArgb(229,242,237)};
    readonly NotifyIcon tray=new NotifyIcon();
    readonly HashSet<string> active=new HashSet<string>();
    Process host;
    SiteLogin login;
    bool quit, closing, minimize, notice, sound, failing;
    readonly Timer bootTimer=new Timer { Interval=20000 };
    readonly Label splash=new Label { Dock=DockStyle.Fill,TextAlign=ContentAlignment.MiddleCenter,
        BackColor=Color.FromArgb(229,242,237),ForeColor=Color.FromArgb(15,88,73),
        Font=new Font("Microsoft YaHei UI",12), Text="图影盒   ·   正在准备工作区…" };
    StreamWriter writer;
    string data;
    Desktop() {
        data=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"TuYingBox");
        // Start the WebView runtime during form setup, before the first paint.
        var preparing=PrepareWeb();
        Text="图影盒 v1.3.1";
        Icon=Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        StartPosition=FormStartPosition.CenterScreen;
        AutoScaleMode=AutoScaleMode.Dpi;
        AutoScaleDimensions=new SizeF(96,96);
        ClientSize=new Size(1130,760);
        MinimumSize=new Size(700,500);
        Controls.Add(view);
        Controls.Add(splash);
        splash.BringToFront();
        bootTimer.Tick+=delegate{ Fail("初始化超过 20 秒。请检查媒体服务和 WebView2 是否可用。"); };
        tray.Icon=Icon; tray.Text=Text;
        tray.DoubleClick+=delegate { Restore(); };
        tray.BalloonTipClicked+=delegate { Restore(); };
        tray.ContextMenuStrip=new ContextMenuStrip();
        tray.ContextMenuStrip.Items.Add("打开图影盒",null,delegate{Restore();});
        tray.ContextMenuStrip.Items.Add("退出",null,delegate{quit=true;Close();});
        FormClosing+=CloseHost;
        Shown+=async delegate {
            try {
                var area=Screen.FromControl(this).WorkingArea;
                float factor;
                using (var g=CreateGraphics()) factor=g.DpiX/96f;
                MinimumSize=new Size(Math.Min(area.Width,(int)(730*factor)),Math.Min(area.Height,(int)(530*factor)));
                Width=Math.Min((int)(1110*factor),area.Width-12);
                Height=Math.Min((int)(812*factor),area.Height-16);
                CenterToScreen();
                bootTimer.Start();
                StartBackend();
                var env=await preparing;
                if(closing)return;
                await view.EnsureCoreWebView2Async(env);
                var web=view.CoreWebView2;
                web.SetVirtualHostNameToFolderMapping("tuyingbox.local",Path.Combine(root,"web"),CoreWebView2HostResourceAccessKind.Deny);
                web.Settings.AreDevToolsEnabled=false;
                web.Settings.AreDefaultContextMenusEnabled=false;
                web.Settings.IsZoomControlEnabled=false;
                web.Settings.AreBrowserAcceleratorKeysEnabled=false;
                web.Settings.AreDefaultScriptDialogsEnabled=true;
                web.Settings.IsStatusBarEnabled=false;
                web.Settings.AreHostObjectsAllowed=false;
                web.NavigationStarting+=(o,e)=>{ if(e.Uri!=Page) e.Cancel=true; };
                web.NewWindowRequested+=(o,e)=>{ e.Handled=true; };
                web.PermissionRequested+=(o,e)=>{e.State=CoreWebView2PermissionState.Deny;};
                web.WebMessageReceived+=Request;
                web.NavigationCompleted+=delegate(object o,CoreWebView2NavigationCompletedEventArgs e){
                    if(closing)return;
                    if(!e.IsSuccess){Fail("无法加载本地界面。"+e.WebErrorStatus);return;}
                    splash.Hide();
                };
                if(File.Exists(Path.Combine(root,"installed.flag"))){
                    try{
                        using(var key=Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Uninstall\TuYingBox_is1",true)){
                            if(key!=null && String.Equals(root.TrimEnd('\\'),Convert.ToString(key.GetValue("InstallLocation")).TrimEnd('\\'),StringComparison.OrdinalIgnoreCase))
                                key.SetValue("DisplayVersion","1.3.1");
                        }
                    }catch(UnauthorizedAccessException){}
                }
                web.Navigate(Page);
            } catch(Exception e) { Fail("请检查运行文件是否完整，并安装 Microsoft Edge WebView2 运行时。\n"+e.Message); }
        };
    }
    async System.Threading.Tasks.Task<CoreWebView2Environment> PrepareWeb(){
        Directory.CreateDirectory(data);
        return await CoreWebView2Environment.CreateAsync(null,Path.Combine(data,"WebView"));
    }
    void Fail(string reason) {
        if(closing || failing)return;
        failing=true; bootTimer.Stop(); Restore();
        bool retry=MessageBox.Show(this,reason+"\n\n重试将重新打开图影盒，取消将退出。",Text,MessageBoxButtons.RetryCancel,MessageBoxIcon.Error)==DialogResult.Retry;
        quit=true; Close();
        if(retry && closing)Process.Start(Application.ExecutablePath);
    }
    void Restore(){Show(); WindowState=FormWindowState.Normal; Activate(); view.Focus();}
    void StartBackend(){
        var start=new ProcessStartInfo(Path.Combine(root,"media-core.exe")) {
            WorkingDirectory=root,UseShellExecute=false,CreateNoWindow=true,RedirectStandardInput=true,
            RedirectStandardOutput=true,RedirectStandardError=true,StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8
        };
        host=new Process { StartInfo=start, EnableRaisingEvents=true };
        string error="";
        host.ErrorDataReceived+=(o,e)=>{ if(e.Data!=null) error=e.Data; };
        host.Exited+=delegate{ if(!closing && IsHandleCreated) BeginInvoke((Action)(()=>Fail("媒体服务意外退出，请检查解压目录。\n"+error))); };
        host.OutputDataReceived+=(o,e)=>{ if(!closing && e.Data!=null && IsHandleCreated) {
            var line=e.Data;
            BeginInvoke((Action)(()=>Receive(line)));
        }};
        host.Start();
        writer=new StreamWriter(host.StandardInput.BaseStream,new UTF8Encoding(false)){AutoFlush=true};
        host.BeginOutputReadLine();host.BeginErrorReadLine();
    }
    void Receive(string line){
        if(closing || view.Source==null || view.Source.AbsoluteUri!=Page)return;
        try{
            if(line.StartsWith("{\"event\"")){
                var msg=json.Deserialize<Dictionary<string,object>>(line);
                var key=(string)msg["event"];
                if(key=="task"){
                    var t=(Dictionary<string,object>)msg["value"];
                    string state=(string)t["status"],id=(string)t["id"];
                    if(new[]{"running","waiting","paused","stopping"}.Contains(state)) active.Add(id);
                    else active.Remove(id);
                }
                if(key=="finished"){
                    if(sound)System.Media.SystemSounds.Asterisk.Play();
                    if(notice){
                        tray.Visible=true;
                        tray.ShowBalloonTip(3500,"图影盒","任务队列已结束，点击查看结果。",ToolTipIcon.Info);
                    }
                }
                if(key=="quit"){quit=true;Close();return;}
            }
            view.CoreWebView2.PostWebMessageAsJson(line);
        } catch(Exception e){Debug.WriteLine(e);}
    }
    void Reply(object id, object value,string error=null){
        view.CoreWebView2.PostWebMessageAsJson(json.Serialize(new{id,value,error}));
    }
    static string Value(Dictionary<string,object> p,string key){
        object val;return p.TryGetValue(key,out val)?Convert.ToString(val):"";
    }
    void Request(object sender,CoreWebView2WebMessageReceivedEventArgs e) {
        if(e.Source!=Page || view.Source.AbsoluteUri!=Page)return;
        object id=null;
        try{
            var msg=json.Deserialize<Dictionary<string,object>>(e.WebMessageAsJson);
            string method=(string)msg["method"];
            if(method=="drop"){
                var paths=e.AdditionalObjects.OfType<CoreWebView2File>().Select(f=>f.Path).ToArray();
                view.CoreWebView2.PostWebMessageAsJson(json.Serialize(new{ @event="drop",value=paths }));
                return;
            }
            id=msg["id"];
            var p=(Dictionary<string,object>)msg["payload"];
            switch(method){
                case "ready":bootTimer.Stop();splash.Hide();Reply(id,true);break;
                case "restartApp":case "exitApp":
                    quit=true;Close();
                    if(method=="restartApp" && closing)Process.Start(Application.ExecutablePath);
                    break;
                case "pick":
                    // Leave the WebView2 callback before entering a modal message loop.
                    BeginInvoke((Action)(()=>ShowPicker(id,Value(p,"kind"),Value(p,"filter"))));
                    break;
                case "clipboard":Reply(id,Clipboard.GetText());break;
                case "copyDetails":
                    Clipboard.SetText(Value(p,"text"));
                    Reply(id,true);break;
                case "managedCookies":Reply(id,SiteLogin.ListSaved(data));break;
                case "deleteCookies":
                    Reply(id,SiteLogin.RemoveSaved(data,Value(p,"site")));break;
                case "loginCookies":
                    if(login!=null){login.Activate();Reply(id,null,"请先完成已打开的登录窗口。");break;}
                    login=new SiteLogin(data,Value(p,"site"),Icon);
                    login.FormClosed+=delegate {
                        string result=login.SavedPath;
                        login=null;
                        if(!closing)Reply(id,result);
                    };
                    // Keep WebView2's message pump free while the other view initializes.
                    BeginInvoke((Action)(()=>{if(!closing && login!=null)login.Show(this);}));
                    break;
                case "hostPrefs":
                    minimize=Value(p,"tray")=="True";notice=Value(p,"notice")=="True";
                    sound=Value(p,"sound")=="True";tray.Visible=minimize||notice;Reply(id,true);break;
                case "startup":
                    using(var key=Registry.CurrentUser.CreateSubKey(@"Software\Microsoft\Windows\CurrentVersion\Run")){
                        if(Value(p,"on")=="True")key.SetValue("TuYingBox","\""+Application.ExecutablePath+"\"");
                        else key.DeleteValue("TuYingBox",false);
                    }
                    Reply(id,true);break;
                case "github":Process.Start("https://github.com/LambertYan129/tuyingbox/releases");Reply(id,true);break;
                case "shutdown":break;
                default:writer.WriteLine(e.WebMessageAsJson);break;
            }
        }catch(Exception ex){Reply(id,null,ex.Message);}
    }
    void ShowPicker(object id,string kind,string filter){
        if(closing)return;
        string[] paths;
        try{
            paths=kind=="folder" ? FolderPicker.Show(Handle) : PickFile(kind,filter);
        }catch(Exception ex){
            if(!closing)Reply(id,null,ex.Message);
            return;
        }
        if(!closing)Reply(id,paths);
    }
    string[] PickFile(string kind,string filter){
        var types=new Dictionary<string,string> {
            {"images","图片|*.jpg;*.jpeg;*.png;*.webp;*.avif;*.bmp;*.gif;*.ico;*.tif;*.tiff"},
            {"video","视频|*.mp4;*.mkv;*.mov;*.webm;*.avi;*.m4v;*.ts;*.mts;*.m2ts;*.wmv;*.flv;*.mpg;*.mpeg;*.3gp;*.ogv"},
            {"audio","音频|*.mp3;*.m4a;*.aac;*.flac;*.wav;*.ogg;*.opus;*.wma;*.aiff;*.aif;*.alac;*.m4b;*.mka"},
            {"pdf","PDF 文档|*.pdf"},{"ass","字幕|*.ass"},{"subtitle","外挂字幕|*.ass;*.ssa;*.srt;*.vtt;*.sup;*.idx;*.sub;*.mks"},{"png","PNG 图片|*.png"},
            {"txt","文本|*.txt"},{"json","设置|*.json"},{"zip","图影盒更新包|*.zip"}
        };
        using(FileDialog dialog=kind=="save"?(FileDialog)new SaveFileDialog():new OpenFileDialog{Multiselect=kind=="files"}){
            dialog.Filter=(types.ContainsKey(filter)?types[filter]+"|":"")+"所有文件|*.*";
            dialog.RestoreDirectory=true;
            if(kind=="save"){
                dialog.DefaultExt=filter;
                dialog.FileName=(filter=="png"?"拼图":filter=="json"?"图影盒设置":"任务日志")+DateTime.Now.ToString("_yyyyMMdd_HHmmss");
            }
            return dialog.ShowDialog(this)==DialogResult.OK ? dialog.FileNames : new string[0];
        }
    }
    void CloseHost(object sender,FormClosingEventArgs e){
        if(!quit && minimize && e.CloseReason==CloseReason.UserClosing){Hide();tray.Visible=true;e.Cancel=true;return;}
        if(active.Count>0 && MessageBox.Show(this,"当前有任务尚未完成，停止任务并退出？",Text,MessageBoxButtons.YesNo,MessageBoxIcon.Question,MessageBoxDefaultButton.Button2)!=DialogResult.Yes){
            quit=false;e.Cancel=true;return;
        }
        closing=true;bootTimer.Stop();bootTimer.Dispose();tray.Visible=false;tray.Dispose();
        try{
            if(host!=null && !host.HasExited){
                writer.WriteLine("{\"method\":\"shutdown\"}");writer.Close();
                if(!host.WaitForExit(6000))host.Kill();
            }
        }catch(Exception ex){Debug.WriteLine(ex);}
    }
    [STAThread] static void Main(){
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new Desktop());
    }
}
