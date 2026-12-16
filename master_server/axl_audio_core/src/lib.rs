use numpy::{PyArray1, PyReadonlyArray1};
use pyo3::exceptions::PyTypeError;
use pyo3::prelude::*;
use pyo3::types::PyBytes;
use std::sync::Mutex;

struct RingState {
    buffer: Vec<i16>,
    write_pos: usize,
    total_samples_written: usize,
}

/// Fixed-size thread-safe circular buffer for raw PCM16 audio stream.
/// Zero dynamic re-allocations during continuous streaming ingestion.
#[pyclass(name = "AudioRingBuffer")]
pub struct RustAudioRingBuffer {
    sample_rate: usize,
    capacity_samples: usize,
    state: Mutex<RingState>,
}

#[pymethods]
impl RustAudioRingBuffer {
    #[new]
    #[pyo3(signature = (capacity_seconds=10.0, sample_rate=16000))]
    fn new(capacity_seconds: f64, sample_rate: usize) -> Self {
        let capacity_samples = ((capacity_seconds * sample_rate as f64).max(0.0)) as usize;
        Self {
            sample_rate,
            capacity_samples,
            state: Mutex::new(RingState {
                buffer: vec![0i16; capacity_samples],
                write_pos: 0,
                total_samples_written: 0,
            }),
        }
    }

    /// Appends raw PCM16 little-endian bytes to the circular buffer.
    /// Returns the number of audio samples written.
    fn write(&self, pcm_bytes: &[u8]) -> usize {
        let n_samples = pcm_bytes.len() / 2;
        if n_samples == 0 || self.capacity_samples == 0 {
            return 0;
        }

        let mut guard = self.state.lock().expect("AudioRingBuffer mutex poisoned");

        if n_samples >= self.capacity_samples {
            let start_sample = n_samples - self.capacity_samples;
            let start_byte = start_sample * 2;
            for (dst, chunk) in guard
                .buffer
                .iter_mut()
                .zip(pcm_bytes[start_byte..].chunks_exact(2))
            {
                *dst = i16::from_le_bytes([chunk[0], chunk[1]]);
            }
            guard.write_pos = 0;
            guard.total_samples_written += n_samples;
            return n_samples;
        }

        let cap = self.capacity_samples;
        let wp = guard.write_pos;
        let end_pos = wp + n_samples;

        if end_pos <= cap {
            for (dst, chunk) in guard.buffer[wp..end_pos]
                .iter_mut()
                .zip(pcm_bytes.chunks_exact(2))
            {
                *dst = i16::from_le_bytes([chunk[0], chunk[1]]);
            }
        } else {
            let chunk1_len = cap - wp;
            let split_byte = chunk1_len * 2;
            for (dst, chunk) in guard.buffer[wp..cap]
                .iter_mut()
                .zip(pcm_bytes[..split_byte].chunks_exact(2))
            {
                *dst = i16::from_le_bytes([chunk[0], chunk[1]]);
            }
            let chunk2_len = n_samples - chunk1_len;
            for (dst, chunk) in guard.buffer[..chunk2_len]
                .iter_mut()
                .zip(pcm_bytes[split_byte..].chunks_exact(2))
            {
                *dst = i16::from_le_bytes([chunk[0], chunk[1]]);
            }
        }

        guard.write_pos = (wp + n_samples) % cap;
        guard.total_samples_written += n_samples;
        n_samples
    }

    /// Retrieves the most recent n_samples as an int16 contiguous numpy array.
    fn get_last_samples<'py>(&self, py: Python<'py>, n_samples: usize) -> Bound<'py, PyArray1<i16>> {
        let guard = self.state.lock().expect("AudioRingBuffer mutex poisoned");
        let count = n_samples
            .min(self.capacity_samples)
            .min(guard.total_samples_written);
        if count == 0 {
            return PyArray1::from_vec(py, Vec::new());
        }

        let cap = self.capacity_samples;
        let start_pos = (guard.write_pos + cap - count) % cap;
        let mut out = Vec::with_capacity(count);

        if start_pos + count <= cap {
            out.extend_from_slice(&guard.buffer[start_pos..start_pos + count]);
        } else {
            out.extend_from_slice(&guard.buffer[start_pos..cap]);
            let rem = (start_pos + count) % cap;
            out.extend_from_slice(&guard.buffer[..rem]);
        }

        PyArray1::from_vec(py, out)
    }

    /// Retrieves the most recent n_samples normalized to float32 [-1.0, 1.0].
    fn get_last_float32<'py>(&self, py: Python<'py>, n_samples: usize) -> Bound<'py, PyArray1<f32>> {
        let guard = self.state.lock().expect("AudioRingBuffer mutex poisoned");
        let count = n_samples
            .min(self.capacity_samples)
            .min(guard.total_samples_written);
        if count == 0 {
            return PyArray1::from_vec(py, Vec::new());
        }

        let cap = self.capacity_samples;
        let start_pos = (guard.write_pos + cap - count) % cap;
        let mut out = Vec::with_capacity(count);

        if start_pos + count <= cap {
            out.extend(
                guard.buffer[start_pos..start_pos + count]
                    .iter()
                    .map(|&s| (s as f32) / 32768.0),
            );
        } else {
            out.extend(
                guard.buffer[start_pos..cap]
                    .iter()
                    .map(|&s| (s as f32) / 32768.0),
            );
            let rem = (start_pos + count) % cap;
            out.extend(
                guard.buffer[..rem]
                    .iter()
                    .map(|&s| (s as f32) / 32768.0),
            );
        }

        PyArray1::from_vec(py, out)
    }

    /// Resets write pointers and zeroes internal storage.
    fn clear(&self) {
        let mut guard = self.state.lock().expect("AudioRingBuffer mutex poisoned");
        guard.buffer.fill(0);
        guard.write_pos = 0;
        guard.total_samples_written = 0;
    }

    #[getter]
    fn total_samples_written(&self) -> usize {
        let guard = self.state.lock().expect("AudioRingBuffer mutex poisoned");
        guard.total_samples_written
    }

    #[getter]
    fn capacity_samples(&self) -> usize {
        self.capacity_samples
    }

    #[getter]
    fn sample_rate(&self) -> usize {
        self.sample_rate
    }
}

/// Removes DC offset, checks RMS silence gate, and peak-normalizes audio for far-field STT.
/// Returns (normalized_float32, rms, applied_gain, is_silence).
#[pyfunction]
#[pyo3(signature = (pcm_samples, silence_rms_threshold=0.0015, max_gain=15.0))]
fn normalize_pcm_for_stt<'py>(
    py: Python<'py>,
    pcm_samples: &Bound<'py, PyAny>,
    silence_rms_threshold: f64,
    max_gain: f64,
) -> PyResult<(Bound<'py, PyArray1<f32>>, f64, f64, bool)> {
    let mut audio_float: Vec<f32> = if let Ok(arr_i16) = pcm_samples.extract::<PyReadonlyArray1<i16>>() {
        let slice = arr_i16.as_slice()?;
        if slice.is_empty() {
            return Ok((PyArray1::from_vec(py, Vec::new()), 0.0, 1.0, true));
        }
        slice.iter().map(|&s| (s as f32) / 32768.0).collect()
    } else if let Ok(arr_f32) = pcm_samples.extract::<PyReadonlyArray1<f32>>() {
        let slice = arr_f32.as_slice()?;
        if slice.is_empty() {
            return Ok((PyArray1::from_vec(py, Vec::new()), 0.0, 1.0, true));
        }
        let max_abs = slice.iter().fold(0.0f32, |acc, &x| acc.max(x.abs()));
        if max_abs > 1.0 {
            slice.iter().map(|&s| s / 32768.0).collect()
        } else {
            slice.to_vec()
        }
    } else {
        return Err(PyTypeError::new_err(
            "pcm_samples must be a 1D numpy array of int16 or float32",
        ));
    };

    let n = audio_float.len() as f64;
    let mean = audio_float.iter().map(|&x| x as f64).sum::<f64>() / n;
    let mean_f32 = mean as f32;

    let mut sum_sq = 0.0f64;
    let mut peak = 0.0f64;
    for sample in &mut audio_float {
        let centered = *sample - mean_f32;
        *sample = centered;
        let c64 = centered as f64;
        sum_sq += c64 * c64;
        let abs_c = c64.abs();
        if abs_c > peak {
            peak = abs_c;
        }
    }

    let rms = (sum_sq / n).sqrt();
    if rms < silence_rms_threshold {
        return Ok((PyArray1::from_vec(py, audio_float), rms, 1.0, true));
    }

    let mut gain = 1.0f64;
    if peak > 1e-6 && peak < 0.85 {
        gain = (0.90 / peak).min(max_gain);
        let gain_f32 = gain as f32;
        for sample in &mut audio_float {
            *sample = (*sample * gain_f32).clamp(-1.0, 1.0);
        }
    }

    Ok((PyArray1::from_vec(py, audio_float), rms, gain, false))
}

/// Encapsulates raw int16 PCM samples into a standard in-memory RIFF/WAV byte stream.
#[pyfunction]
#[pyo3(signature = (pcm_samples, sample_rate=16000))]
fn pcm_to_wav_bytes<'py>(
    py: Python<'py>,
    pcm_samples: PyReadonlyArray1<'py, i16>,
    sample_rate: u32,
) -> PyResult<Bound<'py, PyBytes>> {
    let slice = pcm_samples.as_slice()?;
    let data_len = (slice.len() * 2) as u32;
    let riff_len = 36u32.saturating_add(data_len);
    let byte_rate = sample_rate.saturating_mul(2); // 1 channel * 16-bit (2 bytes)

    let mut buf = Vec::with_capacity(44 + data_len as usize);
    buf.extend_from_slice(b"RIFF");
    buf.extend_from_slice(&riff_len.to_le_bytes());
    buf.extend_from_slice(b"WAVE");
    buf.extend_from_slice(b"fmt ");
    buf.extend_from_slice(&16u32.to_le_bytes()); // PCM fmt chunk size
    buf.extend_from_slice(&1u16.to_le_bytes()); // PCM format
    buf.extend_from_slice(&1u16.to_le_bytes()); // Mono
    buf.extend_from_slice(&sample_rate.to_le_bytes());
    buf.extend_from_slice(&byte_rate.to_le_bytes());
    buf.extend_from_slice(&2u16.to_le_bytes()); // Block align
    buf.extend_from_slice(&16u16.to_le_bytes()); // Bits per sample
    buf.extend_from_slice(b"data");
    buf.extend_from_slice(&data_len.to_le_bytes());

    for &s in slice {
        buf.extend_from_slice(&s.to_le_bytes());
    }

    Ok(PyBytes::new(py, &buf))
}

#[pyfunction]
fn is_rust_accelerated() -> bool {
    true
}

#[pymodule]
fn axl_audio_core(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<RustAudioRingBuffer>()?;
    m.add_function(wrap_pyfunction!(normalize_pcm_for_stt, m)?)?;
    m.add_function(wrap_pyfunction!(pcm_to_wav_bytes, m)?)?;
    m.add_function(wrap_pyfunction!(is_rust_accelerated, m)?)?;
    Ok(())
}
