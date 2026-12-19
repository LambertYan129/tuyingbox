using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Windows.Forms;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.WinForms;

// A dedicated InPrivate WebView. No host bridge, script injection or access to
// a user's external browser profile. Only a button on the native form can save.
sealed class SiteLogin : Form {
    sealed class LoginSite {
        public readonly string Name, Start, Domain;
        public readonly string[] Hosts, SignIn;
        public LoginSite(string name,string start,string domain,string[] hosts,params string[] signIn){
            Name=name; Start="https://"+start; Domain=domain; Hosts=hosts; SignIn=signIn;
        }
        public bool Owns(string host){
            string d=host.TrimStart('.').ToLowerInvariant();
            return d==Domain || d.EndsWith("."+Domain,StringComparison.Ordinal);
        }
        public bool Allows(string value){
            Uri uri;
            return Uri.TryCreate(value,UriKind.Absolute,out uri) && uri.Scheme=="https" &&
                uri.IsDefaultPort && uri.UserInfo=="" && (Owns(uri.IdnHost) || SignIn.Contains(uri.IdnHost));
        }
    }
    static readonly Dictionary<string,LoginSite> sites=new Dictionary<string,LoginSite> {
        {"instagram",new LoginSite("Instagram","www.instagram.com/accounts/login/","instagram.com",
            new[]{"www.instagram.com","instagram.com","i.instagram.com"},"www.facebook.com","m.facebook.com")},
        {"twitter",new LoginSite("X / Twitter","x.com/i/flow/login","x.com",new[]{"x.com","www.x.com"},"twitter.com")},
        {"bilibili",new LoginSite("哔哩哔哩","www.bilibili.com/","bilibili.com",
            new[]{"www.bilibili.com","bilibili.com","api.bilibili.com"})},
        {"douyin",new LoginSite("抖音","www.douyin.com/","douyin.com",new[]{"www.douyin.com","douyin.com"})},
        {"tiktok",new LoginSite("TikTok","www.tiktok.com/login","tiktok.com",new[]{"www.tiktok.com","tiktok.com"})},
        {"youtube",new LoginSite("YouTube","www.youtube.com/","youtube.com",new[]{"www.youtube.com","youtube.com","m.youtube.com"},
            "accounts.google.com","consent.google.com","myaccount.google.com")}
    };
    readonly LoginSite site;
    readonly string key, data;
    readonly WebView2 browser=new WebView2 {Dock=DockStyle.Fill};
    readonly Label address=new Label{AutoEllipsis=true,TextAlign=ContentAlignment.MiddleLeft,Dock=DockStyle.Fill};
    readonly Label note=new Label{Dock=DockStyle.Fill,TextAlign=ContentAlignment.MiddleLeft};
    readonly Button save=new Button{Text="保存登录状态",Enabled=false,Dock=DockStyle.Fill,FlatStyle=FlatStyle.Flat,
        BackColor=Color.FromArgb(6,105,87),ForeColor=Color.White};
    readonly Button retry=new Button{Text="重新打开",Dock=DockStyle.Fill,Enabled=false};
    public string SavedPath="";
    bool closed, saving;

    static string FileFor(string data,string key){
        if(!sites.ContainsKey(key))throw new ArgumentException("请选择支持的网站。");
        return Path.Combine(data,"Sessions",key+".dat");
    }
    public static Dictionary<string,string> ListSaved(string data){
        return sites.Keys.Where(k=>File.Exists(FileFor(data,k))).ToDictionary(k=>k,k=>FileFor(data,k));
    }
    public static bool RemoveSaved(string data,string key){
        File.Delete(FileFor(data,key));
        return true;
    }
    static string Flag(bool value){return value?"TRUE":"FALSE";}
    static bool Safe(string s){return s!=null && s.IndexOfAny(new[]{'\t','\r','\n','\0'})<0;}
    internal static string Serialize(string key,IEnumerable<CoreWebView2Cookie> input){
        var config=sites[key];
        var rows=new SortedDictionary<string,string>(StringComparer.Ordinal);
        var now=DateTime.UtcNow;
        foreach(var c in input){
            if(!config.Owns(c.Domain) || !Safe(c.Domain) || !Safe(c.Name) || String.IsNullOrEmpty(c.Name) ||
                !Safe(c.Value) || !Safe(c.Path) || !c.Path.StartsWith("/"))continue;
            string expires="";
            if(!c.IsSession){
                var expiration=c.Expires.ToUniversalTime();
                if(expiration<=now)continue;
                expires=new DateTimeOffset(expiration).ToUnixTimeSeconds().ToString(System.Globalization.CultureInfo.InvariantCulture);
            }
            string id=String.Join("\t",c.Domain,c.Path,c.Name);
            rows[id]=String.Join("\t",(c.IsHttpOnly?"#HttpOnly_":"")+c.Domain,Flag(c.Domain.StartsWith(".")),
                c.Path,Flag(c.IsSecure),expires,c.Name,c.Value);
        }
        if(rows.Count==0)return "";
        return "# Netscape HTTP Cookie File\n"+String.Join("\n",rows.Values)+"\n";
    }
    internal static string Store(string data,string key,string payload){
        string path=FileFor(data,key);
        if(String.IsNullOrEmpty(payload))throw new InvalidDataException();
        byte[] plain=Encoding.UTF8.GetBytes(payload);
        byte[] encrypted;
        try{
            encrypted=ProtectedData.Protect(plain, Encoding.UTF8.GetBytes("TuYingBox:session:v1:"+key),
                DataProtectionScope.CurrentUser);
        }finally{Array.Clear(plain,0,plain.Length);}
        Directory.CreateDirectory(Path.GetDirectoryName(path));
        string tmp=path+"."+Guid.NewGuid().ToString("N")+".tmp";
        try{
            File.WriteAllBytes(tmp,encrypted);
            if(File.Exists(path))File.Replace(tmp,path,null);
            else File.Move(tmp,path);
        }finally{if(File.Exists(tmp))File.Delete(tmp);}
        return path;
    }
    public SiteLogin(string data,string key,Icon icon){
        FileFor(data,key);
        this.key=key; this.data=data; site=sites[key];
        Text="登录 "+site.Name+" · 图影盒";
        Icon=icon; StartPosition=FormStartPosition.CenterParent;
        Font=new Font("Microsoft YaHei UI",10);
        AutoScaleMode=AutoScaleMode.Dpi;AutoScaleDimensions=new SizeF(96,96);
        ClientSize=new Size(850,730); MinimumSize=new Size(560,440);
        BackColor=Color.FromArgb(240,247,245);
        var top=new TableLayoutPanel{Dock=DockStyle.Top,Height=50,ColumnCount=2,Padding=new Padding(12,3,10,3)};
        top.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        top.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,112));
        top.Controls.Add(address,0,0);top.Controls.Add(retry,1,0);
        var bottom=new TableLayoutPanel{Dock=DockStyle.Bottom,Height=82,ColumnCount=2,Padding=new Padding(12,8,10,8)};
        bottom.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
        bottom.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute,152));
        bottom.Controls.Add(note,0,0);bottom.Controls.Add(save,1,0);
        Controls.Add(browser);Controls.Add(top);Controls.Add(bottom);
        address.Text="正在打开 "+site.Name+" 官方网站…";
        note.Text="请在网页内登录，回到 "+site.Domain+" 后保存。仅将本站 Cookies 加密保存在本机。";
        Shown+=Open;
        FormClosed+=delegate {closed=true;};
        retry.Click+=delegate{browser.CoreWebView2.Navigate(site.Start);};
        save.Click+=SaveSession;
    }
    async void Open(object sender,EventArgs args){
        try{
            var area=Screen.FromControl(this).WorkingArea;
            Width=Math.Min(Width,area.Width-20);Height=Math.Min(Height,area.Height-28);
            CenterToParent();
            var env=await CoreWebView2Environment.CreateAsync(null,Path.Combine(data,"LoginView"));
            if(closed)return;
            var opts=env.CreateCoreWebView2ControllerOptions();
            opts.ProfileName="LoginSite-"+key;
            opts.IsInPrivateModeEnabled=true;
            await browser.EnsureCoreWebView2Async(env,opts);
            if(closed)return;
            var web=browser.CoreWebView2;
            web.Settings.AreHostObjectsAllowed=false;
            web.Settings.IsWebMessageEnabled=false;
            web.Settings.AreDevToolsEnabled=false;
            web.Settings.AreDefaultContextMenusEnabled=false;
            web.Settings.IsPasswordAutosaveEnabled=false;
            web.Settings.IsGeneralAutofillEnabled=false;
            web.PermissionRequested+=(o,e)=>{e.State=CoreWebView2PermissionState.Deny;};
            web.DownloadStarting+=(o,e)=>{e.Cancel=true;};
            web.NewWindowRequested+=(o,e)=>{
                e.Handled=true;
                if(site.Allows(e.Uri))web.Navigate(e.Uri);
            };
            web.NavigationStarting+=(o,e)=>{
                save.Enabled=false;
                if(!site.Allows(e.Uri)){
                    e.Cancel=true;
                    note.Text="已阻止跳往其他网站。请使用本站登录，或手动导入 Netscape 文件。";
                }else address.Text="正在打开  "+new Uri(e.Uri).GetLeftPart(UriPartial.Authority);
            };
            web.NavigationCompleted+=(o,e)=>{
                if(closed)return;
                bool ok=e.IsSuccess && site.Allows(web.Source);
                if(!ok){
                    save.Enabled=false;
                    address.Text="页面未能打开 · "+e.WebErrorStatus;
                    note.Text="检查系统网络后重新打开。若网站限制内嵌登录，可手动选择 Netscape 文件。";
                    return;
                }
                var uri=new Uri(web.Source);
                address.Text=uri.GetLeftPart(UriPartial.Authority)+"     ·     独立登录窗口";
                save.Enabled=!saving && site.Owns(uri.IdnHost);
                note.Text=save.Enabled?"登录成功后再保存。仅将本站 Cookies 加密保存在本机，关闭窗口可取消。":
                    "完成登录后请返回 "+site.Domain+"，不会保存其他网站的 Cookies。";
            };
            retry.Enabled=true;
            web.Navigate(site.Start);
        }catch(Exception){
            if(!closed)address.Text="登录窗口初始化失败，请更新 WebView2 或手动选择 Netscape 文件。";
        }
    }
    async void SaveSession(object sender,EventArgs args){
        if(saving || closed || !save.Enabled)return;
        saving=true;save.Enabled=false;
        try{
            var web=browser.CoreWebView2;
            if(!site.Allows(web.Source) || !site.Owns(new Uri(web.Source).IdnHost))return;
            var cookies=new List<CoreWebView2Cookie>();
            foreach(var host in site.Hosts){
                cookies.AddRange(await web.CookieManager.GetCookiesAsync("https://"+host+"/"));
                if(closed)return;
            }
            string payload=Serialize(key,cookies);
            if(payload.Length==0){
                note.Text="还没有可保存的本站 Cookies。请在网页内完成登录。";
                return;
            }
            if(key=="instagram" && !cookies.Any(c=>site.Owns(c.Domain) && c.Name=="sessionid" && !String.IsNullOrEmpty(c.Value))){
                note.Text="尚未检测到 Instagram 登录状态，请先完成登录或验证。";
                return;
            }
            if(closed || !site.Allows(web.Source) || !site.Owns(new Uri(web.Source).IdnHost))return;
            SavedPath=Store(data,key,payload);
            Close();
        }catch(Exception){
            if(!closed)note.Text="保存登录状态失败。请检查当前 Windows 用户的数据目录是否可写，再试一次。";
        }finally{
            saving=false;
            if(!closed)save.Enabled=site.Allows(browser.CoreWebView2.Source) &&
                site.Owns(new Uri(browser.CoreWebView2.Source).IdnHost);
        }
    }
}
