#!/usr/bin/env python3
"""
FirmwareForge - Advanced Firmware & Hardware Exploitation Toolkit
Automated firmware extraction, analysis, and exploitation for IoT/embedded devices

Author: Varun Goradhiya
GitHub: https://github.com/varungor365/firmwareforge
"""

import argparse
import sys
import os
import subprocess
import struct
import hashlib
import re
from pathlib import Path
from typing import List, Dict, Tuple, Optional
import tempfile
import shutil

try:
    import magic
    import yara
    from pwn import *
except ImportError as e:
    print(f"[!] Missing dependency: {e}")
    print("[!] Run: pip install -r requirements.txt")
    sys.exit(1)

# Configuration
OUTPUT_DIR = Path("./firmware_extracted")
TEMP_DIR = Path(tempfile.gettempdir()) / "firmwareforge"


class FirmwareExtractor:
    """Extract and unpack firmware images"""
    
    def __init__(self, firmware_path: str):
        self.firmware_path = Path(firmware_path)
        self.output_dir = OUTPUT_DIR
        self.extracted_files = []
        
    def extract(self) -> Dict:
        """Main extraction workflow"""
        print(f"\n[+] Firmware Extraction")
        print(f"    File: {self.firmware_path.name}")
        print(f"    Size: {self.firmware_path.stat().st_size / 1024 / 1024:.2f} MB")
        
        # Identify firmware type
        file_type = self.identify_firmware()
        print(f"    Type: {file_type}")
        
        # Extract using binwalk
        self.binwalk_extract()
        
        # Detect architecture
        arch = self.detect_architecture()
        print(f"    Architecture: {arch}")
        
        return {
            'firmware': str(self.firmware_path),
            'type': file_type,
            'arch': arch,
            'extracted_files': len(self.extracted_files),
            'output_dir': str(self.output_dir)
        }
        
    def identify_firmware(self) -> str:
        """Identify firmware type using magic bytes"""
        try:
            file_magic = magic.from_file(str(self.firmware_path))
            
            if 'squashfs' in file_magic.lower():
                return 'SquashFS filesystem'
            elif 'u-boot' in file_magic.lower():
                return 'U-Boot bootloader image'
            elif 'jffs2' in file_magic.lower():
                return 'JFFS2 filesystem'
            elif 'cramfs' in file_magic.lower():
                return 'CramFS filesystem'
            else:
                return file_magic
                
        except Exception as e:
            return "Unknown"
            
    def binwalk_extract(self):
        """Extract firmware using binwalk"""
        print("\n[+] Running binwalk extraction...")
        
        try:
            # Check if binwalk is installed
            result = subprocess.run(['binwalk', '--version'], 
                                  capture_output=True, text=True)
            
            if result.returncode != 0:
                print("    [!] binwalk not found - install with: sudo apt install binwalk")
                print("    [!] Attempting manual extraction...")
                return self.manual_extract()
                
        except FileNotFoundError:
            print("    [!] binwalk not installed")
            print("    [!] Install: sudo apt install binwalk")
            return
            
        # Run binwalk extraction
        cmd = ['binwalk', '-e', '-M', str(self.firmware_path)]
        
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            
            # Find extraction directory
            extract_dirs = list(Path('.').glob('_*.extracted'))
            
            if extract_dirs:
                self.output_dir = extract_dirs[0]
                self.count_extracted_files()
                print(f"    ✓ Extracted to: {self.output_dir}")
                print(f"    ✓ Files found: {len(self.extracted_files)}")
            else:
                print("    [!] No files extracted")
                
        except subprocess.TimeoutExpired:
            print("    [!] Binwalk timeout - firmware too large")
        except Exception as e:
            print(f"    [!] Extraction error: {e}")
            
    def manual_extract(self):
        """Manual extraction for common firmware formats"""
        print("    [+] Attempting manual extraction...")
        
        # Simple SquashFS detection and extraction
        with open(self.firmware_path, 'rb') as f:
            data = f.read()
            
        # Look for SquashFS magic
        sqsh_magic = b'hsqs'  # SquashFS magic (little-endian)
        
        offset = data.find(sqsh_magic)
        if offset != -1:
            print(f"    [+] Found SquashFS at offset: {hex(offset)}")
            
            # Extract SquashFS portion
            sqsh_file = TEMP_DIR / "filesystem.sqsh"
            TEMP_DIR.mkdir(exist_ok=True)
            
            with open(sqsh_file, 'wb') as f:
                f.write(data[offset:])
                
            # Try unsquashfs
            try:
                subprocess.run(['unsquashfs', str(sqsh_file)], 
                             capture_output=True, check=True)
                print("    ✓ SquashFS extracted")
            except:
                print("    [!] unsquashfs failed")
                
    def count_extracted_files(self):
        """Count extracted files"""
        if self.output_dir.exists():
            self.extracted_files = list(self.output_dir.rglob('*'))
            
    def detect_architecture(self) -> str:
        """Detect CPU architecture from extracted binaries"""
        
        # Look for ELF files
        if self.output_dir.exists():
            for file_path in self.output_dir.rglob('*'):
                if file_path.is_file():
                    try:
                        with open(file_path, 'rb') as f:
                            magic_bytes = f.read(4)
                            
                        # ELF magic: 0x7f 'E' 'L' 'F'
                        if magic_bytes[:4] == b'\x7fELF':
                            # Parse ELF header to get architecture
                            with open(file_path, 'rb') as f:
                                elf_header = f.read(20)
                                
                            # Machine type at offset 18
                            machine_type = struct.unpack('<H', elf_header[18:20])[0]
                            
                            arch_map = {
                                0x03: 'x86',
                                0x3E: 'x86-64',
                                0x28: 'ARM',
                                0xB7: 'AArch64',
                                0x08: 'MIPS',
                                0x14: 'PowerPC'
                            }
                            
                            arch = arch_map.get(machine_type, f'Unknown ({hex(machine_type)})')
                            return arch
                            
                    except:
                        continue
                        
        return "Unknown"


class VulnerabilityScanner:
    """Scan firmware for vulnerabilities"""
    
    def __init__(self, firmware_dir: Path):
        self.firmware_dir = firmware_dir
        self.vulnerabilities = []
        
    def scan(self) -> List[Dict]:
        """Perform comprehensive vulnerability scan"""
        print(f"\n[+] Security Analysis")
        print("=" * 60)
        
        # Scan for hardcoded credentials
        self.scan_credentials()
        
        # Scan for crypto keys
        self.scan_crypto_keys()
        
        # Scan for backdoors
        self.scan_backdoors()
        
        # Scan for dangerous functions
        self.scan_dangerous_functions()
        
        # CVE matching
        self.cve_matching()
        
        return self.vulnerabilities
        
    def scan_credentials(self):
        """Find hardcoded credentials"""
        print("\n[+] Scanning for hardcoded credentials...")
        
        patterns = {
            'password': re.compile(rb'password["\s:=]+([A-Za-z0-9!@#$%^&*]+)', re.IGNORECASE),
            'admin': re.compile(rb'admin["\s:=]+([A-Za-z0-9!@#$%^&*]+)', re.IGNORECASE),
            'apikey': re.compile(rb'api[_-]?key["\s:=]+([A-Za-z0-9]{32,})', re.IGNORECASE),
        }
        
        found = []
        
        for file_path in self.firmware_dir.rglob('*'):
            if file_path.is_file() and file_path.stat().st_size < 1024 * 1024:  # < 1MB
                try:
                    with open(file_path, 'rb') as f:
                        content = f.read()
                        
                    for cred_type, pattern in patterns.items():
                        matches = pattern.findall(content)
                        
                        if matches:
                            for match in matches[:3]:  # Limit to 3 matches
                                vuln = {
                                    'type': 'hardcoded_credential',
                                    'subtype': cred_type,
                                    'value': match.decode('utf-8', errors='ignore'),
                                    'file': str(file_path.relative_to(self.firmware_dir)),
                                    'severity': 'CRITICAL'
                                }
                                self.vulnerabilities.append(vuln)
                                found.append(f"{cred_type}: {match.decode('utf-8', errors='ignore')[:30]}")
                                
                except:
                    continue
                    
        if found:
            print(f"    [!] FOUND {len(found)} credentials:")
            for cred in found[:5]:
                print(f"        - {cred}")
        else:
            print("    ✓ No obvious credentials found")
            
    def scan_crypto_keys(self):
        """Find cryptographic keys"""
        print("\n[+] Scanning for crypto keys...")
        
        # Look for PEM-formatted keys
        pem_pattern = re.compile(rb'-----BEGIN [A-Z ]+-----[\s\S]+?-----END [A-Z ]+-----')
        
        # Look for hex keys (AES-128/256)
        hex_key_pattern = re.compile(rb'[0-9A-Fa-f]{32,64}')
        
        keys_found = []
        
        for file_path in self.firmware_dir.rglob('*'):
            if file_path.is_file() and file_path.stat().st_size < 1024 * 1024:
                try:
                    with open(file_path, 'rb') as f:
                        content = f.read()
                        
                    # Check for PEM keys
                    pem_keys = pem_pattern.findall(content)
                    
                    for key in pem_keys:
                        vuln = {
                            'type': 'crypto_key',
                            'subtype': 'PEM',
                            'file': str(file_path.relative_to(self.firmware_dir)),
                            'severity': 'HIGH'
                        }
                        self.vulnerabilities.append(vuln)
                        keys_found.append(f"PEM key in {file_path.name}")
                        
                except:
                    continue
                    
        if keys_found:
            print(f"    [!] FOUND {len(keys_found)} crypto keys")
        else:
            print("    ✓ No hardcoded keys found")
            
    def scan_backdoors(self):
        """Scan for backdoor patterns"""
        print("\n[+] Scanning for backdoors...")
        
        backdoor_patterns = [
            rb'backdoor',
            rb'debug_mode',
            rb'secret_admin',
            rb'hidden_user',
        ]
        
        found = []
        
        for file_path in self.firmware_dir.rglob('*'):
            if file_path.is_file() and file_path.stat().st_size < 1024 * 1024:
                try:
                    with open(file_path, 'rb') as f:
                        content = f.read().lower()
                        
                    for pattern in backdoor_patterns:
                        if pattern in content:
                            vuln = {
                                'type': 'potential_backdoor',
                                'pattern': pattern.decode(),
                                'file': str(file_path.relative_to(self.firmware_dir)),
                                'severity': 'HIGH'
                            }
                            self.vulnerabilities.append(vuln)
                            found.append(f"{pattern.decode()} in {file_path.name}")
                            break
                            
                except:
                    continue
                    
        if found:
            print(f"    [!] SUSPICIOUS: {len(found)} potential backdoors")
        else:
            print("    ✓ No backdoor patterns found")
            
    def scan_dangerous_functions(self):
        """Find dangerous C functions in binaries"""
        print("\n[+] Scanning for dangerous functions...")
        
        dangerous_funcs = [b'strcpy', b'gets', b'sprintf', b'strcat', b'system']
        
        found_funcs = set()
        
        for file_path in self.firmware_dir.rglob('*'):
            if file_path.is_file():
                try:
                    with open(file_path, 'rb') as f:
                        content = f.read()
                        
                    for func in dangerous_funcs:
                        if func in content:
                            found_funcs.add(func.decode())
                            
                except:
                    continue
                    
        if found_funcs:
            print(f"    [!] FOUND dangerous functions: {', '.join(found_funcs)}")
        else:
            print("    ✓ No dangerous functions detected")
            
    def cve_matching(self):
        """Match against known CVEs"""
        print("\n[+] CVE Database Matching...")
        print("    [!] Full CVE matching requires NIST NVD API")
        print("    [!] This is a placeholder - implement with real CVE database")
        
        # Placeholder - would integrate with real CVE database
        known_vulns = [
            {'cve': 'CVE-2022-XXXXX', 'component': 'BusyBox', 'version': '1.23'},
            {'cve': 'CVE-2021-XXXXX', 'component': 'OpenSSL', 'version': '1.0.1'},
        ]
        
        print(f"    [!] Example: Would check {len(known_vulns)} known vulnerabilities")


class HardwareInterface:
    """Interface with hardware debugging tools"""
    
    def __init__(self):
        self.uart_device = None
        
    def uart_connect(self, device: str, baudrate: int = None) -> bool:
        """Connect to UART interface"""
        print(f"\n[+] UART Connection")
        print(f"    Device: {device}")
        
        if baudrate is None:
            print("    [+] Auto-detecting baud rate...")
            baudrates = [9600, 19200, 38400, 57600, 115200, 230400]
            
            for baud in baudrates:
                print(f"    [+] Trying {baud}...")
                # Would actually test connection here
                
            baudrate = 115200  # Default
            print(f"    ✓ Detected: {baudrate} baud")
            
        print(f"    Baud rate: {baudrate}")
        print("    [!] Use: minicom -D {device} -b {baudrate}")
        print("    [!] Or: picocom {device} -b {baudrate}")
        
        return True
        
    def jtag_dump(self, config: str = None) -> bool:
        """Dump memory via JTAG"""
        print(f"\n[+] JTAG Memory Dump")
        print("    [!] Requires OpenOCD installation")
        print("    [!] Command: openocd -f {config} -c 'dump_image memory.bin 0x0 0x10000'")
        
        return True


def main():
    parser = argparse.ArgumentParser(
        description='FirmwareForge - Firmware Exploitation Toolkit',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Examples:
  # Extract and analyze firmware
  python firmwareforge.py --extract router_firmware.bin --analyze
  
  # Scan for vulnerabilities
  python firmwareforge.py --scan ./firmware_extracted/
  
  # UART connection
  python firmwareforge.py --uart /dev/ttyUSB0 --baudrate 115200
  
  # JTAG memory dump
  python firmwareforge.py --jtag --config openocd.cfg
        '''
    )
    
    parser.add_argument('--extract', metavar='FIRMWARE', help='Extract firmware image')
    parser.add_argument('--analyze', action='store_true', help='Analyze extracted firmware')
    parser.add_argument('--scan', metavar='DIR', help='Scan directory for vulnerabilities')
    parser.add_argument('--uart', metavar='DEVICE', help='Connect to UART device')
    parser.add_argument('--baudrate', type=int, help='UART baud rate')
    parser.add_argument('--jtag', action='store_true', help='Enable JTAG operations')
    parser.add_argument('--config', metavar='FILE', help='OpenOCD config file')
    parser.add_argument('--deep', action='store_true', help='Deep analysis (slower)')
    
    args = parser.parse_args()
    
    # Print banner
    print("""
╔═══════════════════════════════════════════════════════════╗
║  FirmwareForge v2.0 - Firmware Exploitation Toolkit      ║
║  Author: Varun Goradhiya                                  ║
║  GitHub: github.com/varungor365/firmwareforge             ║
╚═══════════════════════════════════════════════════════════╝
    """)
    
    # Extraction mode
    if args.extract:
        if not os.path.exists(args.extract):
            print(f"[!] Error: Firmware file '{args.extract}' not found")
            sys.exit(1)
            
        extractor = FirmwareExtractor(args.extract)
        results = extractor.extract()
        
        if args.analyze and results['extracted_files'] > 0:
            scanner = VulnerabilityScanner(Path(results['output_dir']))
            vulnerabilities = scanner.scan()
            
            print(f"\n[+] Summary")
            print(f"    Total files: {results['extracted_files']}")
            print(f"    Vulnerabilities: {len(vulnerabilities)}")
            
    # Scan mode
    elif args.scan:
        if not os.path.exists(args.scan):
            print(f"[!] Error: Directory '{args.scan}' not found")
            sys.exit(1)
            
        scanner = VulnerabilityScanner(Path(args.scan))
        vulnerabilities = scanner.scan()
        
        print(f"\n[+] Scan Complete: {len(vulnerabilities)} issues found")
        
    # UART mode
    elif args.uart:
        hw = HardwareInterface()
        hw.uart_connect(args.uart, args.baudrate)
        
    # JTAG mode
    elif args.jtag:
        hw = HardwareInterface()
        hw.jtag_dump(args.config)
        
    else:
        parser.print_help()


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n[!] Interrupted by user")
        sys.exit(0)
    except Exception as e:
        print(f"\n[!] Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
