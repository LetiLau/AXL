use serde::{Deserialize, Serialize};
use std::process::Command;
use tracing::info;

use crate::telemetry::platform_name;

#[derive(Debug, Deserialize)]
pub struct CommandPayload {
    pub command: String,
    #[allow(dead_code)]
    pub args: Option<Vec<String>>,
    #[allow(dead_code)]
    pub target: Option<String>,
}

#[derive(Debug, Serialize)]
pub struct ActionResponse {
    pub status: &'static str,
    pub message: String,
}

#[derive(Debug)]
pub enum ActionError {
    BadRequest(String),
    ExecutionFailed(String),
}

fn run_checked(program: &str, args: &[&str]) -> Result<(), ActionError> {
    let status = Command::new(program)
        .args(args)
        .status()
        .map_err(|e| ActionError::ExecutionFailed(format!("Failed to launch '{program}': {e}")))?;

    if status.success() {
        Ok(())
    } else {
        Err(ActionError::ExecutionFailed(format!(
            "'{program}' exited with status {status}"
        )))
    }
}

fn spawn_detached(program: &str, args: &[&str]) -> Result<(), ActionError> {
    Command::new(program)
        .args(args)
        .spawn()
        .map_err(|e| ActionError::ExecutionFailed(format!("Failed to spawn '{program}': {e}")))?;
    Ok(())
}

/// Cross-platform dispatcher for privileged and automation tasks.
pub fn execute_system_action(payload: &CommandPayload) -> Result<ActionResponse, ActionError> {
    let clean_cmd = payload.command.trim().to_lowercase();
    let os = platform_name();
    info!("Dispatching system action: '{}' on {}", clean_cmd, os);

    match clean_cmd.as_str() {
        // 1. Screen Lock
        "lock" | "lock_screen" | "screen_lock" => {
            if cfg!(target_os = "linux") {
                if run_checked("loginctl", &["lock-session"]).is_ok() {
                    return Ok(ActionResponse {
                        status: "success",
                        message: "Session locked via loginctl.".into(),
                    });
                }
                run_checked("xdg-screensaver", &["lock"])?;
                return Ok(ActionResponse {
                    status: "success",
                    message: "Session locked via xdg-screensaver.".into(),
                });
            } else if cfg!(target_os = "windows") {
                run_checked("rundll32.exe", &["user32.dll,LockWorkStation"])?;
                return Ok(ActionResponse {
                    status: "success",
                    message: "Windows workstation locked.".into(),
                });
            }
        }

        // 2. Suspend / Sleep
        "suspend" | "sleep" => {
            if cfg!(target_os = "linux") {
                run_checked("systemctl", &["suspend"])?;
                return Ok(ActionResponse {
                    status: "success",
                    message: "System suspended.".into(),
                });
            } else if cfg!(target_os = "windows") {
                run_checked("rundll32.exe", &["powrprof.dll,SetSuspendState", "0,1,0"])?;
                return Ok(ActionResponse {
                    status: "success",
                    message: "Windows system entered sleep.".into(),
                });
            }
        }

        // 3. Media Controls
        "play" | "pause" | "play_pause" | "toggle_media" => {
            if cfg!(target_os = "linux") {
                run_checked("playerctl", &["play-pause"])?;
                return Ok(ActionResponse {
                    status: "success",
                    message: "Media play/pause toggled via playerctl.".into(),
                });
            }
        }

        "mute" => {
            if cfg!(target_os = "linux") {
                run_checked("amixer", &["-D", "pulse", "set", "Master", "1+", "toggle"])?;
                return Ok(ActionResponse {
                    status: "success",
                    message: "Audio mute toggled.".into(),
                });
            }
        }

        // 4. Custom Allowed Commands / Scripts
        "open_terminal" | "terminal" => {
            if cfg!(target_os = "linux") {
                spawn_detached("x-terminal-emulator", &[])?;
                return Ok(ActionResponse {
                    status: "success",
                    message: "Terminal emulator launched.".into(),
                });
            } else if cfg!(target_os = "windows") {
                spawn_detached("wt.exe", &[])?;
                return Ok(ActionResponse {
                    status: "success",
                    message: "Windows Terminal launched.".into(),
                });
            }
        }

        _ => {}
    }

    Err(ActionError::BadRequest(format!(
        "Unrecognized or unauthorized slave command: '{}'",
        payload.command
    )))
}
