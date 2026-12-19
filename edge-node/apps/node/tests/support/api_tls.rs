use std::net::SocketAddr;
use std::path::Path;
use std::time::Duration;

const SERVER_NAME: &str = "iotkit-edge-node.local";

pub fn client_with_certificate(
    address: SocketAddr,
    certificate: reqwest::Certificate,
) -> reqwest::Client {
    reqwest::Client::builder()
        .no_proxy()
        .resolve(SERVER_NAME, address)
        .tls_built_in_root_certs(false)
        .add_root_certificate(certificate)
        .timeout(Duration::from_secs(5))
        .build()
        .unwrap()
}

pub fn trusted_client(data_dir: &Path, address: SocketAddr) -> (reqwest::Client, String) {
    let pem = std::fs::read(data_dir.join("tls/cert.pem")).unwrap();
    let certificate = reqwest::Certificate::from_pem(&pem).unwrap();
    (
        client_with_certificate(address, certificate),
        format!("https://{SERVER_NAME}:{}", address.port()),
    )
}
