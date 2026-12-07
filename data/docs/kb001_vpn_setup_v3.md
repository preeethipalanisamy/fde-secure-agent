# VPN Setup Guide (v3)

## Installing the client
- Install the Meridian Connect client, version 5.2 or later, from the software portal.
- Supported systems are Windows 11, macOS 14 and Ubuntu 22.04.
- The VPN gateway is vpn-gw-02.meridian.example.
- Split tunnelling is disabled by default for security reasons.

## Signing in
- Sign in with your corporate username and approve the prompt in your authenticator app.
- Multi-factor approval must be completed within 60 seconds.

## Troubleshooting VPN errors
- Error ERR-4012 means the device certificate has expired. Renew it in the self-service portal at portal.meridian.example/certs. Renewal takes about 15 minutes.
- Error ERR-4015 means the multi-factor approval timed out. Retry and approve the prompt within 60 seconds.
- Error ERR-4020 means the account is not in the VPN access group. Raise an access request with category AC.
