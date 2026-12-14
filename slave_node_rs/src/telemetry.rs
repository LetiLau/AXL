use serde::Serialize;
use std::collections::{HashMap, HashSet};
use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;
use sysinfo::System;

use crate::AppState;

pub fn platform_name() -> &'static str {
    if cfg!(target_os = "linux") {
        "Linux"
    } else if cfg!(target_os = "windows") {
        "Windows"
    } else if cfg!(target_os = "macos") {
        "Darwin"
    } else {
        std::env::consts::OS
    }
}

fn round1(val: f64) -> f64 {
    (val * 10.0).round() / 10.0
}

fn round2(val: f64) -> f64 {
    (val * 100.0).round() / 100.0
}

#[derive(Serialize)]
pub struct CpuTelemetry {
    pub usage_percent: f64,
    pub temperature_c: Option<f64>,
    pub cores_percent: Vec<f64>,
    pub core_count: usize,
    pub freq_mhz: Option<f64>,
}

#[derive(Serialize)]
pub struct GpuInfo {
    pub name: String,
    #[serde(rename = "type")]
    pub gpu_type: String,
    pub usage_percent: f64,
    pub temperature_c: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub memory_used_mb: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub memory_total_mb: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub freq_mhz: Option<f64>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub max_freq_mhz: Option<f64>,
}

#[derive(Serialize)]
pub struct FanInfo {
    pub label: String,
    pub rpm: u64,
}

#[derive(Serialize)]
pub struct MemoryTelemetry {
    pub total_gb: f64,
    pub used_gb: f64,
    pub available_gb: f64,
    pub percent: f64,
}

#[derive(Serialize)]
pub struct DiskTelemetry {
    pub total_gb: f64,
    pub used_gb: f64,
    pub free_gb: f64,
    pub percent: f64,
}

#[derive(Serialize)]
pub struct TempEntry {
    pub label: String,
    pub current: f64,
    pub high: Option<f64>,
}

#[derive(Serialize)]
pub struct BatteryInfo {
    pub percent: f64,
    pub power_plugged: bool,
    pub secsleft: Option<i64>,
}

#[derive(Serialize)]
pub struct SystemTelemetry {
    pub hostname: String,
    pub platform: &'static str,
    pub platform_release: String,
    pub uptime_seconds: u64,
    pub cpu: CpuTelemetry,
    pub gpus: Vec<GpuInfo>,
    pub fans: Vec<FanInfo>,
    pub memory: MemoryTelemetry,
    pub disk: DiskTelemetry,
    pub temperatures: HashMap<String, Vec<TempEntry>>,
    pub battery: Option<BatteryInfo>,
}

fn read_trimmed(path: &Path) -> Option<String> {
    fs::read_to_string(path).ok().map(|s| s.trim().to_string())
}

fn get_fan_info() -> Vec<FanInfo> {
    let mut fans = Vec::new();
    if !cfg!(target_os = "linux") {
        return fans;
    }

    let Ok(hwmon_dirs) = fs::read_dir("/sys/class/hwmon") else {
        return fans;
    };

    for entry in hwmon_dirs.flatten() {
        let dir = entry.path();
        let chip_name = read_trimmed(&dir.join("name")).unwrap_or_else(|| "fan".into());

        let Ok(files) = fs::read_dir(&dir) else {
            continue;
        };

        for f in files.flatten() {
            let fname = f.file_name().to_string_lossy().to_string();
            if fname.starts_with("fan") && fname.ends_with("_input") {
                if let Some(rpm_str) = read_trimmed(&f.path()) {
                    if let Ok(rpm) = rpm_str.parse::<u64>() {
                        let prefix = fname.trim_end_matches("_input");
                        let label = read_trimmed(&dir.join(format!("{prefix}_label")))
                            .unwrap_or_else(|| format!("{chip_name} {prefix}"));
                        fans.push(FanInfo { label, rpm });
                    }
                }
            }
        }
    }

    fans
}

fn get_battery_info() -> Option<BatteryInfo> {
    if !cfg!(target_os = "linux") {
        return None;
    }

    let power_supply = Path::new("/sys/class/power_supply");
    let entries = fs::read_dir(power_supply).ok()?;

    let mut ac_online = false;
    let mut bat_dir: Option<PathBuf> = None;

    for entry in entries.flatten() {
        let path = entry.path();
        let ptype = read_trimmed(&path.join("type")).unwrap_or_default();
        if ptype == "Mains" {
            if read_trimmed(&path.join("online")).as_deref() == Some("1") {
                ac_online = true;
            }
        } else if ptype == "Battery" && bat_dir.is_none() {
            bat_dir = Some(path);
        }
    }

    let bat = bat_dir?;
    let capacity = read_trimmed(&bat.join("capacity"))?
        .parse::<f64>()
        .ok()?;
    let status = read_trimmed(&bat.join("status")).unwrap_or_default();
    let power_plugged = ac_online || status.eq_ignore_ascii_case("Charging") || status.eq_ignore_ascii_case("Full");

    Some(BatteryInfo {
        percent: round1(capacity),
        power_plugged,
        secsleft: None,
    })
}

fn resolve_linux_pci_gpu_name(card_path: &Path) -> Option<String> {
    let pci_slot = fs::canonicalize(card_path.join("device"))
        .ok()
        .and_then(|p| p.file_name().map(|n| n.to_string_lossy().to_string()));

    let mut cmd = Command::new("lspci");
    if let Some(slot) = &pci_slot {
        cmd.args(["-s", slot]);
    }

    let out = cmd.output().ok()?;
    if !out.status.success() {
        return None;
    }

    let stdout = String::from_utf8_lossy(&out.stdout);
    for line in stdout.lines() {
        let lower = line.to_lowercase();
        if lower.contains("vga compatible")
            || lower.contains("3d controller")
            || lower.contains("display controller")
        {
            if let Some(idx) = line.find("controller:") {
                let mut raw = line[idx + "controller:".len()..].trim().to_string();
                if let Some(rev_idx) = raw.find("(rev ") {
                    raw = raw[..rev_idx].trim().to_string();
                }
                if let (Some(open), Some(close)) = (raw.rfind('['), raw.rfind(']')) {
                    if close > open + 1 {
                        let b_name = raw[open + 1..close].trim().to_string();
                        let raw_lower = raw.to_lowercase();
                        let vendor = if raw_lower.contains("intel") {
                            "Intel "
                        } else if raw_lower.contains("amd") {
                            "AMD "
                        } else if raw_lower.contains("nvidia") {
                            "NVIDIA "
                        } else {
                            ""
                        };
                        if !vendor.is_empty()
                            && !b_name.to_lowercase().contains(vendor.trim().to_lowercase().as_str())
                        {
                            return Some(format!("{vendor}{b_name}"));
                        }
                        return Some(b_name);
                    }
                }
                return Some(raw);
            }
        }
    }

    None
}

fn get_gpu_info() -> Vec<GpuInfo> {
    let mut gpus = Vec::new();
    let mut seen_names = HashSet::new();

    // 1. Dedicated GPU: NVIDIA via nvidia-smi
    if let Ok(out) = Command::new("nvidia-smi")
        .args([
            "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
            "--format=csv,noheader,nounits",
        ])
        .output()
    {
        if out.status.success() {
            let stdout = String::from_utf8_lossy(&out.stdout);
            for line in stdout.lines() {
                let parts: Vec<&str> = line.split(',').map(|s| s.trim()).collect();
                if parts.len() >= 5 {
                    let g_name = parts[0].to_string();
                    seen_names.insert(g_name.to_lowercase());
                    let usage = parts[1].parse::<f64>().unwrap_or(0.0);
                    let temp = parts[2].parse::<f64>().ok();
                    let m_used = parts[3].parse::<f64>().ok();
                    let m_tot = parts[4].parse::<f64>().ok();
                    gpus.push(GpuInfo {
                        name: g_name,
                        gpu_type: "dedicated".into(),
                        usage_percent: round1(usage),
                        temperature_c: temp,
                        memory_used_mb: m_used,
                        memory_total_mb: m_tot,
                        freq_mhz: None,
                        max_freq_mhz: None,
                    });
                }
            }
        }
    }

    // 2. Linux DRM Driver Cards (Intel i915/xe, AMD amdgpu/radeon)
    if cfg!(target_os = "linux") {
        if let Ok(entries) = fs::read_dir("/sys/class/drm") {
            let mut cards: Vec<PathBuf> = entries
                .flatten()
                .map(|e| e.path())
                .filter(|p| {
                    p.file_name()
                        .and_then(|n| n.to_str())
                        .map(|n| n.starts_with("card") && !n.contains('-'))
                        .unwrap_or(false)
                })
                .collect();
            cards.sort();

            for card in cards {
                let uevent_path = card.join("device/uevent");
                let Ok(content) = fs::read_to_string(&uevent_path) else {
                    continue;
                };

                if content.contains("DRIVER=nvidia") {
                    continue;
                }

                if content.contains("DRIVER=i915") || content.contains("DRIVER=xe") {
                    let cur_freq = [
                        "gt_cur_freq_mhz",
                        "gt_act_freq_mhz",
                        "gt/gt0/act_freq_mhz",
                        "gt/gt0/cur_freq_mhz",
                        "gt/cur_freq_mhz",
                    ]
                    .iter()
                    .find_map(|rel| read_trimmed(&card.join(rel))?.parse::<f64>().ok());

                    let max_freq = [
                        "gt_max_freq_mhz",
                        "gt_RP0_freq_mhz",
                        "gt/gt0/max_freq_mhz",
                        "gt/max_freq_mhz",
                    ]
                    .iter()
                    .find_map(|rel| read_trimmed(&card.join(rel))?.parse::<f64>().ok());

                    let usage = match (cur_freq, max_freq) {
                        (Some(c), Some(m)) if m > 0.0 => round1((c / m * 100.0).clamp(0.0, 100.0)),
                        _ => 0.0,
                    };

                    let resolved_name =
                        resolve_linux_pci_gpu_name(&card).unwrap_or_else(|| "N/A".into());
                    let is_arc = resolved_name.to_lowercase().contains("arc")
                        || content.to_lowercase().contains("arc");

                    gpus.push(GpuInfo {
                        name: resolved_name,
                        gpu_type: if is_arc { "dedicated" } else { "integrated" }.into(),
                        usage_percent: usage,
                        temperature_c: None,
                        memory_used_mb: None,
                        memory_total_mb: None,
                        freq_mhz: cur_freq.map(round1),
                        max_freq_mhz: max_freq.map(round1),
                    });
                } else if content.contains("DRIVER=amdgpu") || content.contains("DRIVER=radeon") {
                    let usage = read_trimmed(&card.join("device/gpu_busy_percent"))
                        .and_then(|s| s.parse::<f64>().ok())
                        .unwrap_or(0.0);

                    let vram_used_mb = read_trimmed(&card.join("device/mem_info_vram_used"))
                        .and_then(|s| s.parse::<u64>().ok())
                        .map(|b| round1(b as f64 / (1024.0 * 1024.0)));
                    let vram_total_mb = read_trimmed(&card.join("device/mem_info_vram_total"))
                        .and_then(|s| s.parse::<u64>().ok())
                        .map(|b| round1(b as f64 / (1024.0 * 1024.0)));

                    let mut amd_temp = None;
                    if let Ok(hwmons) = fs::read_dir(card.join("device/hwmon")) {
                        for h in hwmons.flatten() {
                            if let Ok(files) = fs::read_dir(h.path()) {
                                for f in files.flatten() {
                                    let fname = f.file_name().to_string_lossy().to_string();
                                    if fname.starts_with("temp") && fname.ends_with("_input") {
                                        if let Some(t) = read_trimmed(&f.path())
                                            .and_then(|s| s.parse::<f64>().ok())
                                        {
                                            amd_temp = Some(round1(t / 1000.0));
                                            break;
                                        }
                                    }
                                }
                            }
                            if amd_temp.is_some() {
                                break;
                            }
                        }
                    }

                    let amd_name =
                        resolve_linux_pci_gpu_name(&card).unwrap_or_else(|| "N/A".into());
                    let is_dedicated = vram_total_mb.map(|v| v > 1024.0).unwrap_or(false);

                    gpus.push(GpuInfo {
                        name: amd_name,
                        gpu_type: if is_dedicated {
                            "dedicated"
                        } else {
                            "integrated"
                        }
                        .into(),
                        usage_percent: round1(usage),
                        temperature_c: amd_temp,
                        memory_used_mb: vram_used_mb,
                        memory_total_mb: vram_total_mb,
                        freq_mhz: None,
                        max_freq_mhz: None,
                    });
                }
            }
        }
    }

    // 3. Windows Multi-GPU Fallback
    if cfg!(target_os = "windows") && gpus.is_empty() {
        if let Ok(out) = Command::new("powershell")
            .args([
                "-NoProfile",
                "-Command",
                "Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name",
            ])
            .output()
        {
            if out.status.success() {
                let stdout = String::from_utf8_lossy(&out.stdout);
                for line in stdout.lines() {
                    let name = line.trim().to_string();
                    if !name.is_empty() && seen_names.insert(name.to_lowercase()) {
                        let lower = name.to_lowercase();
                        let is_ded = ["geforce", "rtx", "gtx", "radeon rx", "quadro", "arc "]
                            .iter()
                            .any(|k| lower.contains(k));
                        gpus.push(GpuInfo {
                            name,
                            gpu_type: if is_ded { "dedicated" } else { "integrated" }.into(),
                            usage_percent: 0.0,
                            temperature_c: None,
                            memory_used_mb: None,
                            memory_total_mb: None,
                            freq_mhz: None,
                            max_freq_mhz: None,
                        });
                    }
                }
            }
        }
    }

    gpus
}

pub fn collect_system_telemetry(state: &AppState) -> SystemTelemetry {
    let (cpu_usage, cores_percent, core_count, freq_mhz, mem_total, mem_used, mem_avail) = {
        let mut sys = state.sys.lock().expect("sys mutex poisoned");
        sys.refresh_cpu_usage();
        sys.refresh_memory();

        let global_cpu = sys.global_cpu_usage() as f64;
        let cpus = sys.cpus();
        let cores: Vec<f64> = cpus.iter().map(|c| round1(c.cpu_usage() as f64)).collect();
        let freq = cpus.first().map(|c| c.frequency() as f64).filter(|&f| f > 0.0);

        (
            round1(global_cpu),
            cores,
            cpus.len(),
            freq.map(round1),
            sys.total_memory(),
            sys.used_memory(),
            sys.available_memory(),
        )
    };

    let disk_metrics = {
        let mut disks = state.disks.lock().expect("disks mutex poisoned");
        disks.refresh(true);

        let target_mount = if cfg!(target_os = "windows") {
            "C:\\"
        } else {
            "/"
        };

        let disk = disks
            .list()
            .iter()
            .find(|d| d.mount_point().to_string_lossy() == target_mount)
            .or_else(|| disks.list().first());

        if let Some(d) = disk {
            let total = d.total_space();
            let free = d.available_space();
            let used = total.saturating_sub(free);
            let pct = if total > 0 {
                round1(used as f64 / total as f64 * 100.0)
            } else {
                0.0
            };
            let gb = 1024.0 * 1024.0 * 1024.0;
            DiskTelemetry {
                total_gb: round2(total as f64 / gb),
                used_gb: round2(used as f64 / gb),
                free_gb: round2(free as f64 / gb),
                percent: pct,
            }
        } else {
            DiskTelemetry {
                total_gb: 0.0,
                used_gb: 0.0,
                free_gb: 0.0,
                percent: 0.0,
            }
        }
    };

    let (temperatures, primary_cpu_temp) = {
        let mut comps = state.components.lock().expect("components mutex poisoned");
        comps.refresh(true);

        let mut map: HashMap<String, Vec<TempEntry>> = HashMap::new();
        let mut best_priority: u8 = u8::MAX;
        let mut primary: Option<f64> = None;

        for c in comps.list() {
            if let Some(temp) = c.temperature() {
                let label = c.label().to_string();
                let current_val = round1(temp as f64);
                let entry = TempEntry {
                    label: label.clone(),
                    current: current_val,
                    high: c.max().map(|m| round1(m as f64)),
                };

                let lower = label.to_lowercase();
                // Priority-ordered selection so Package/Tctl/Tdie always wins over Core 0 or generic CPU/chassis sensors
                let priority: u8 = if lower.contains("package") || lower.contains("tctl") || lower.contains("tdie") {
                    0
                } else if lower.contains("core 0") {
                    1
                } else if lower.contains("cpu") {
                    2
                } else if lower.contains("acpitz") {
                    3
                } else {
                    4
                };

                if priority < best_priority {
                    best_priority = priority;
                    primary = Some(current_val);
                }

                map.entry(label).or_default().push(entry);
            }
        }

        (map, primary)
    };

    let gb = 1024.0 * 1024.0 * 1024.0;
    let mem_pct = if mem_total > 0 {
        round1(mem_used as f64 / mem_total as f64 * 100.0)
    } else {
        0.0
    };

    SystemTelemetry {
        hostname: System::host_name().unwrap_or_else(|| "unknown".into()),
        platform: platform_name(),
        platform_release: System::os_version().unwrap_or_else(|| "unknown".into()),
        uptime_seconds: state.start_time.elapsed().as_secs(),
        cpu: CpuTelemetry {
            usage_percent: cpu_usage,
            temperature_c: primary_cpu_temp,
            cores_percent: cores_percent,
            core_count,
            freq_mhz,
        },
        gpus: get_gpu_info(),
        fans: get_fan_info(),
        memory: MemoryTelemetry {
            total_gb: round2(mem_total as f64 / gb),
            used_gb: round2(mem_used as f64 / gb),
            available_gb: round2(mem_avail as f64 / gb),
            percent: mem_pct,
        },
        disk: disk_metrics,
        temperatures,
        battery: get_battery_info(),
    }
}
