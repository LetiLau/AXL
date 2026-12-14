mod actions;
mod telemetry;

use axum::{
    extract::State,
    http::StatusCode,
    response::IntoResponse,
    routing::{get, post},
    Json, Router,
};
use serde::Serialize;
use std::{
    net::SocketAddr,
    sync::{Arc, Mutex},
    time::Instant,
};
use sysinfo::{Components, Disks, System};
use tracing::{error, info};

use crate::actions::{execute_system_action, ActionError, CommandPayload};
use crate::telemetry::{collect_system_telemetry, platform_name};

pub struct AppState {
    pub start_time: Instant,
    pub sys: Mutex<System>,
    pub disks: Mutex<Disks>,
    pub components: Mutex<Components>,
}

#[derive(Serialize)]
struct HealthResponse {
    status: &'static str,
    node: &'static str,
    platform: &'static str,
    uptime_sec: u64,
}

#[derive(Serialize)]
struct ErrorDetail {
    detail: String,
}

async fn health_check(State(state): State<Arc<AppState>>) -> Json<HealthResponse> {
    Json(HealthResponse {
        status: "online",
        node: "AXL-Slave",
        platform: platform_name(),
        uptime_sec: state.start_time.elapsed().as_secs(),
    })
}

async fn get_telemetry(State(state): State<Arc<AppState>>) -> impl IntoResponse {
    // Run blocking sysinfo/process polling on Tokio's blocking pool
    let result = tokio::task::spawn_blocking(move || collect_system_telemetry(&state)).await;

    match result {
        Ok(data) => (StatusCode::OK, Json(data)).into_response(),
        Err(err) => {
            error!("Telemetry task panicked: {}", err);
            (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(ErrorDetail {
                    detail: format!("Telemetry error: {err}"),
                }),
            )
                .into_response()
        }
    }
}

async fn execute_command(Json(payload): Json<CommandPayload>) -> impl IntoResponse {
    let cmd_for_log = payload.command.clone();
    let res = tokio::task::spawn_blocking(move || execute_system_action(&payload)).await;

    match res {
        Ok(Ok(response)) => (StatusCode::OK, Json(response)).into_response(),
        Ok(Err(ActionError::BadRequest(msg))) => {
            (StatusCode::BAD_REQUEST, Json(ErrorDetail { detail: msg })).into_response()
        }
        Ok(Err(ActionError::ExecutionFailed(msg))) => {
            error!("Error executing command '{}': {}", cmd_for_log, msg);
            (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(ErrorDetail {
                    detail: format!("Execution error: {msg}"),
                }),
            )
                .into_response()
        }
        Err(err) => {
            error!("Command task panicked for '{}': {}", cmd_for_log, err);
            (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(ErrorDetail {
                    detail: format!("Execution error: {err}"),
                }),
            )
                .into_response()
        }
    }
}

#[tokio::main]
async fn main() {
    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| "axl_slave=info".into()),
        )
        .init();

    let port: u16 = std::env::var("AXL_SLAVE_PORT")
        .ok()
        .and_then(|v| v.parse().ok())
        .unwrap_or(8001);

    let mut sys = System::new_all();
    sys.refresh_cpu_usage();

    let state = Arc::new(AppState {
        start_time: Instant::now(),
        sys: Mutex::new(sys),
        disks: Mutex::new(Disks::new_with_refreshed_list()),
        components: Mutex::new(Components::new_with_refreshed_list()),
    });

    let app = Router::new()
        .route("/health", get(health_check))
        .route("/telemetry", get(get_telemetry))
        .route("/execute", post(execute_command))
        .with_state(state);

    let addr = SocketAddr::from(([0, 0, 0, 0], port));
    info!(
        "Starting A-X-L Slave Daemon (Rust) on port {} ({})...",
        port,
        platform_name()
    );

    let listener = tokio::net::TcpListener::bind(addr)
        .await
        .expect("Failed to bind TCP listener");

    axum::serve(listener, app)
        .with_graceful_shutdown(shutdown_signal())
        .await
        .expect("Server error");
}

async fn shutdown_signal() {
    let _ = tokio::signal::ctrl_c().await;
    info!("Shutdown signal received, stopping A-X-L Slave Daemon.");
}
