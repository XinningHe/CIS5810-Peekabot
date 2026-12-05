# Reconstruction and metric validation

MapAnything is the workstation's offline reconstruction backend. It accepts images alone or images with camera calibration and predicts a dense colored point cloud, camera-to-world transforms, pinhole intrinsics, and per-pixel quality scores. Its learned scale and quality scores need independent checks before planning. Release 1.1.1 added Apple Silicon MPS inference. The workstation pins 1.1.3, which also avoids downloading a second set of encoder weights when restoring a complete checkpoint. [MapAnything paper](https://map-anything.github.io/assets/MapAnything.pdf), [MPS support](https://github.com/facebookresearch/map-anything/pull/131), [1.1.3 release](https://github.com/facebookresearch/map-anything/releases/tag/v1.1.3)

## Backend comparison

| Backend | Geometry and practical scope |
| --- | --- |
| MapAnything | Dense multi-view geometry and learned metric scale with optional calibration. Atlas already consumes its output. Use the Apache checkpoint for the workstation. [Official code](https://github.com/facebookresearch/map-anything), [model card](https://huggingface.co/facebook/map-anything-apache) |
| Depth Anything 3 | Any-view models output joint depth and camera parameters. Base and Small are Apache-licensed comparison candidates. The 1.40B Nested variant adds learned metric scaling and uses CC BY-NC 4.0. The upstream API's autocast dtype selection calls CUDA, so measure explicit MPS execution before adopting it. [Official code and model table](https://github.com/ByteDance-Seed/Depth-Anything-3), [inference API](https://github.com/ByteDance-Seed/Depth-Anything-3/blob/main/src/depth_anything_3/api.py) |
| VGGT and VGGT-Ω | Infer camera parameters and dense scene geometry. Use an external metric reference for physical scale. The published VGGT-Ω demo uses CUDA, the checkpoints are access-gated, and reported memory is for an NVIDIA A100. [VGGT paper](https://arxiv.org/abs/2503.11651), [VGGT-Ω code](https://github.com/facebookresearch/vggt-omega) |
| Pi3X | Supports optional intrinsics, camera pose, and depth inputs and predicts approximate metric scale. Candidate for a later comparison against the same held-out physical references. [Official code](https://github.com/yyfz/Pi3) |
| COLMAP | Sparse image matching, triangulation, and bundle adjustment provide a geometric comparison and can estimate shared intrinsics. CPU sparse reconstruction is available on macOS. The official dense stereo accelerators target CUDA and HIP, so treat sparse COLMAP as an independent pose and scale-checking option. [Install guide](https://colmap.github.io/install.html), [camera models](https://colmap.github.io/cameras.html), [shared intrinsics](https://colmap.github.io/faq.html#share-intrinsics) |

## Reducing physical setup

For a quick preview, capture overlapping static-room keyframes with translation and different viewing angles. Image-only reconstruction can estimate intrinsics and scene shape. Preserve the reported scale as model-predicted until the scene passes physical checks. Apparent motion and feature overlap are capture heuristics. A rotation-only scan can pass both while leaving depth poorly constrained.

For repeat use, calibrate the camera once per capture mode and reuse that calibration when camera identity, resolution, and cropping match. A ChArUco board supports partial board visibility. Shared-intrinsic estimates from multi-view bundle adjustment are an alternative to try on held-out frames with translation and broad image coverage. [OpenCV ChArUco calibration](https://docs.opencv.org/4.x/da/d13/tutorial_aruco_calibration.html), [COLMAP camera models](https://colmap.github.io/cameras.html)

A practical follow-up experiment uses a measured board whose axes define a floor frame and whose corners set scale. Include the board in several well-separated scan views. Use independently measured room baselines and check points away from the board to evaluate scale drift and shape error. Keep those measurements out of fitting. If the checks fail or the floor orientation is ambiguous, retain the preview and keep metric planning disabled. The existing surveyed-landmark workflow supports controlled comparisons across the room.

Feature-based relocalization can match a live frame to accepted scan views and solve PnP with their 3D correspondences. Require inliers across the query image, positive depth, and agreement between multiple reference views. Score camera pose against held-out measured poses because PnP reprojection error only measures image fit. A low-texture, repeated-pattern, or independently moving scene can still fail localization. [OpenCV PnP](https://docs.opencv.org/4.x/d5/d1f/calib3d_solvePnP.html), [Hierarchical Localization](https://github.com/cvg/Hierarchical-Localization)

Floor-plane extraction can use robust plane fitting with an orientation and height cue from gravity or a reference board. Check coverage and separation from competing surfaces such as walls and tables. Atlas can then use observed camera rays and obstacle heights to separate free, occupied, and unseen space. Retain unseen space as unknown when evaluating traversability. [Open3D plane segmentation](https://www.open3d.org/docs/latest/tutorial/t_geometry/pointcloud.html#plane-segmentation)

## Reproducibility

The reconstruction source pin is MapAnything `9d1db2dd728bd8a10e74b15d2eb646e1bf933791`. Its DINOv2 encoder architecture loads from the local Torch Hub cache at `7764ea0f912e53c92e82eb78a2a1631e92725fc8`. The full model checkpoint includes the encoder weights. [MapAnything release](https://github.com/facebookresearch/map-anything/releases/tag/v1.1.3), [DINOv2 source](https://github.com/facebookresearch/dinov2/tree/7764ea0f912e53c92e82eb78a2a1631e92725fc8)

| Checkpoint file | SHA-256 |
| --- | --- |
| `model.safetensors` | `fa06c0fdccefc5048e072c85935d5789b1e36b307f3859033c17f9dcb9fd5201` |
| `config.json` | `65701d09d99ed37a21d295f0d138978b3d584ab3bccdbcb4a2853da212b676c5` |

Both files come from `facebook/map-anything-apache` snapshot `00f9c245bbcb60522d1ed7f9e9d88462c6e3f38a`. [Pinned snapshot](https://huggingface.co/facebook/map-anything-apache/tree/00f9c245bbcb60522d1ed7f9e9d88462c6e3f38a), [publisher checkpoint hash](https://huggingface.co/facebook/map-anything-apache/blob/00f9c245bbcb60522d1ed7f9e9d88462c6e3f38a/model.safetensors)

## Recorded reconstruction smoke test

On December 5, 2026 the Apple M5 Pro with 24 GB unified memory ran the Atlas adapter on three real 4032×3024 photographs from the publisher's Dino museum example. The fixed exhibits and architecture overlap across views, with a few peripheral visitors. The input had no camera calibration or surveyed measurements. The result is an unvalidated preview. [Pinned recorded fixture](https://huggingface.co/spaces/facebook/map-anything/tree/a2889918f62e433a6674e9bb02811c9508a57ec3/examples/Dino)

The isolated arm64 Python 3.11.2 environment used Torch and TorchAudio 2.9.1, TorchVision 0.24.1, NumPy 2.4.6, and OpenCV Headless 4.10.0.84. `pip check` passed. A permissive dependency allowed TorchAudio 2.11.0, which passed `pip check` but failed native import with an unresolved Torch symbol. Pinning the matching TorchAudio fixed the ABI mismatch.

The adapter produced three 392×518 colored views. MPS ran in FP32 with its generic CPU fallback unset. Both model parameters and all three point-map tensors were on `mps:0`. The initial MPS run duplicated two of the source views and disagreed substantially with CPU geometry. Preserve that run as a failed integrity test. The adapter now stages MPS input transfers synchronously and rejects any result whose denormalized RGB differs from the corresponding processed keyframe.
