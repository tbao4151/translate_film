using System.Security.Cryptography;
using System.Text;

namespace VietsubStudio.AIProviders;

public static class KeyStore
{
    private static readonly string KeyFile = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData,
            Environment.SpecialFolderOption.Create), "VietsubStudio", "credentials", "gemini.dpapi");

    public static string Load() => Load(KeyFile);
    public static void Save(string apiKey) => Save(KeyFile, apiKey);
    public static void Clear()
    {
        if (File.Exists(KeyFile)) File.Delete(KeyFile);
    }

    internal static string Validate(string apiKey)
    {
        var key = apiKey.Trim();
        if (key.Length is 0 or > 1024 || key.Any(c => c is < '!' or > '~'))
            throw new ArgumentException("Kiểm tra lại khóa Gemini API.");
        return key;
    }

    internal static string Load(string file)
    {
        if (!File.Exists(file)) return "";
        if (new FileInfo(file).Length > 16_384)
            throw new InvalidDataException("Tệp khóa Gemini không hợp lệ.");
        try
        {
            var bytes = ProtectedData.Unprotect(File.ReadAllBytes(file), null, DataProtectionScope.CurrentUser);
            try { return Validate(Encoding.UTF8.GetString(bytes)); }
            finally { CryptographicOperations.ZeroMemory(bytes); }
        }
        catch (CryptographicException)
        {
            throw new InvalidDataException("Windows không thể mở khóa Gemini đã lưu. Hãy nhập lại khóa.");
        }
    }

    internal static void Save(string file, string apiKey)
    {
        var bytes = Encoding.UTF8.GetBytes(Validate(apiKey));
        byte[] encrypted;
        try { encrypted = ProtectedData.Protect(bytes, null, DataProtectionScope.CurrentUser); }
        finally { CryptographicOperations.ZeroMemory(bytes); }

        Directory.CreateDirectory(Path.GetDirectoryName(file)!);
        var temp = $"{file}.{Guid.NewGuid():N}.tmp";
        try
        {
            File.WriteAllBytes(temp, encrypted);
            File.Move(temp, file, overwrite: true);
        }
        finally { File.Delete(temp); }
    }
}
