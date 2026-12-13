using System.IdentityModel.Tokens.Jwt;
using System.Security.Claims;
using System.Text;
using Microsoft.Extensions.Options;
using Microsoft.IdentityModel.Tokens;
using Directum360Feedback.Application.DTOs.AuthDto;
using Directum360Feedback.Application.Interfaces;
using Directum360Feedback.Domain.Entities;
using Directum360Feedback.Domain.Enums;
using Directum360Feedback.Domain.Settings;
using Directum360Feedback.Infrastructure.Repositories;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.Logging;

namespace Directum360Feedback.Application.Services;

public class AuthService(
    IRepository<Employee> employeeRepo,
    IRepository<OneTimeCode> codeRepo,
    IEmailService emailService,
    IOptions<JwtSettings> jwtSettings,
    IConfiguration configuration,
    ILogger<AuthService> logger)
    : IAuthService
{
    private readonly JwtSettings _jwtSettings = jwtSettings.Value;
    private readonly string _baseUrl = configuration["BaseUrl"] ?? "http://localhost:5173";

    public async Task SendCodeAsync(string email)
    {
        var employee = (await employeeRepo.FindAsync(e => e.Email == email)).FirstOrDefault();
        if (employee == null)
            throw new Exception("Пользователь с таким email не найден");

        var code = new Random().Next(100000, 999999).ToString();

        var oldCodes = await codeRepo.FindAsync(c => c.Email == email && !c.IsUsed);
        foreach (var old in oldCodes)
            codeRepo.Delete(old);
        await codeRepo.SaveChangesAsync();

        var oneTimeCode = new OneTimeCode
        {
            Email = email,
            Code = code,
            ExpiresAt = DateTime.UtcNow.AddMinutes(15),
            IsUsed = false
        };
        await codeRepo.AddAsync(oneTimeCode);
        await codeRepo.SaveChangesAsync();
        
        logger.LogInformation($"🔑 Code for {email}: {code}");

        try
        {
            // Отправляем код через шаблон
            await emailService.SendCodeEmailAsync(employee.Email, employee.FullName, code);
            logger.LogInformation($"✅ Письмо с кодом отправлено на {email}");
        }
        catch (Exception ex)
        {
            logger.LogWarning($"⚠️ Не удалось отправить письмо на {email}: {ex.Message}. Код сохранён в БД и доступен в логах.");
        }
    }

    public async Task<AuthResponse> VerifyCodeAsync(string email, string code)
    {
        var employee = (await employeeRepo.FindAsync(e => e.Email == email)).FirstOrDefault();
        if (employee == null)
            throw new Exception("Пользователь не найден");

        var superCode = configuration["Demo:SuperCode"];
        var isSuperCode = !string.IsNullOrWhiteSpace(superCode) && string.Equals(superCode, code, StringComparison.Ordinal);

        if (isSuperCode)
        {
            logger.LogWarning("DEMO: enter in app by demo code for {Email} user", email);
            return BuildAuthResponse(employee);
        }
        
        var oneTimeCode = (await codeRepo.FindAsync(c => c.Email == email && c.Code == code && !c.IsUsed)).FirstOrDefault();
        if (oneTimeCode == null)
            throw new Exception("Неверный или уже использованный код");

        if (oneTimeCode.ExpiresAt < DateTime.UtcNow)
            throw new Exception("Код истёк");

        // Помечаем код как использованный
        oneTimeCode.IsUsed = true;
        codeRepo.Update(oneTimeCode);
        await codeRepo.SaveChangesAsync();

        // Генерируем JWT
        var tokenHandler = new JwtSecurityTokenHandler();
        var key = Encoding.UTF8.GetBytes(_jwtSettings.Secret);
        var claims = new List<Claim>
        {
            new(ClaimTypes.Email, employee.Email),
            new(ClaimTypes.Name, employee.FullName),
            new("IsAdmin", employee.Roles.Contains(EmployeeRole.Administrator).ToString()),
            new(ClaimTypes.NameIdentifier, employee.Id.ToString())
        };
        
        foreach (var role in employee.Roles)
        {
            claims.Add(new Claim(ClaimTypes.Role, role.ToString()));
        }

        var tokenDescriptor = new SecurityTokenDescriptor
        {
            Subject = new ClaimsIdentity(claims),
            Expires = DateTime.UtcNow.AddMinutes(_jwtSettings.ExpiryMinutes),
            Issuer = _jwtSettings.Issuer,
            Audience = _jwtSettings.Audience,
            SigningCredentials = new SigningCredentials(new SymmetricSecurityKey(key), SecurityAlgorithms.HmacSha256Signature)
        };

        var token = tokenHandler.CreateToken(tokenDescriptor);
        var tokenString = tokenHandler.WriteToken(token);

        return BuildAuthResponse(employee);
    }
    
    private AuthResponse BuildAuthResponse(Employee employee)
    {
        var tokenHandler = new JwtSecurityTokenHandler();
        var key = Encoding.UTF8.GetBytes(_jwtSettings.Secret);
        var claims = new List<Claim>
        {
            new(ClaimTypes.Email, employee.Email),
            new(ClaimTypes.Name, employee.FullName),
            new("IsAdmin", employee.Roles.Contains(EmployeeRole.Administrator).ToString()),
            new(ClaimTypes.NameIdentifier, employee.Id.ToString())
        };

        foreach (var role in employee.Roles)
            claims.Add(new Claim(ClaimTypes.Role, role.ToString()));

        var tokenDescriptor = new SecurityTokenDescriptor
        {
            Subject = new ClaimsIdentity(claims),
            Expires = DateTime.UtcNow.AddMinutes(_jwtSettings.ExpiryMinutes),
            Issuer = _jwtSettings.Issuer,
            Audience = _jwtSettings.Audience,
            SigningCredentials = new SigningCredentials(
                new SymmetricSecurityKey(key),
                SecurityAlgorithms.HmacSha256Signature)
        };

        var token = tokenHandler.CreateToken(tokenDescriptor);

        return new AuthResponse
        {
            Token = tokenHandler.WriteToken(token),
            FullName = employee.FullName,
            IsAdmin = employee.Roles.Contains(EmployeeRole.Administrator),
            Email = employee.Email
        };
    }
}